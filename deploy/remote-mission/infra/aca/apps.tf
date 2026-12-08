# Le hub et le relais reçoivent hub.json en secret monté (/etc/myskills/hub.json) : la configuration donnée en
# variable (hub_config), complétée par ce que l'infrastructure connaît (environnement, stockage, identités,
# registre, adresse du relais). Apps en azapi : seul hub.json est monté (azurerm monterait tous les secrets, sous
# leur nom), et les secrets passent en écriture seule (sensitive_body), sans être gardés dans l'état.

locals {
  relay_address = local.egress ? "http://${azurerm_container_app_environment.relay[0].static_ip_address}:${var.relay_port}" : ""
  backend = merge(var.hub_config.hub.backend, {
    kind               = "aca"
    subscription       = data.azurerm_client_config.courant.subscription_id
    resource_group     = azurerm_resource_group.missions.name
    environment        = azurerm_container_app_environment.sessions.name
    storage_account    = azurerm_storage_account.files.name
    identity_client_id = azurerm_user_assigned_identity.hub.client_id
    registry           = { server = local.registry.login_server, identity = azurerm_user_assigned_identity.pull.id }
  })
  final_config = merge(
    var.hub_config,
    { hub = merge(var.hub_config.hub, { backend = local.backend }) },
    local.egress ? { egress = merge(try(var.hub_config.egress, {}), { proxy = local.relay_address }) } : {},
  )
  secret_names  = nonsensitive(keys(var.hub_secrets))
  config_secret = [{ name = "hub-json", value = jsonencode(local.final_config) }]
  app_secrets   = [for name in local.secret_names : { name = lower(replace(name, "_", "-")), value = var.hub_secrets[name] }]
  app_env       = [for name in local.secret_names : { name = name, secretRef = lower(replace(name, "_", "-")) }]
  egress_secret = local.egress ? [{ name = "egress-secret", value = var.egress_secret }] : []
  egress_env    = local.egress ? [{ name = "EGRESS_SECRET", secretRef = "egress-secret" }] : []
  config_volume = {
    name        = "configuration"
    storageType = "Secret"
    secrets     = [{ secretRef = "hub-json", path = "hub.json" }]
  }
  registries = [{ server = local.registry.login_server, identity = azurerm_user_assigned_identity.pull.id }]
}

# -- relais de sortie ----------------------------------------------------------------------------------
resource "azapi_resource" "relay" {
  count     = local.egress && var.deploy_apps ? 1 : 0
  type      = "Microsoft.App/containerApps@2024-03-01"
  name      = "${var.prefix}-relais"
  parent_id = azurerm_resource_group.missions.id
  location  = var.location
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.pull.id]
  }
  body = {
    properties = {
      environmentId       = azurerm_container_app_environment.relay[0].id
      workloadProfileName = "Consumption"
      configuration = {
        activeRevisionsMode = "Single"
        registries          = local.registries
        ingress = {
          external    = true # dans le réseau : l'environnement est interne
          transport   = "tcp"
          targetPort  = var.relay_port
          exposedPort = var.relay_port
        }
      }
      template = {
        containers = [{
          name    = "relais"
          image   = var.hub_image
          command = ["python", "/opt/myskills/deploy/remote-mission/service/scripts/egress_proxy.py", "serve", "--config", "/etc/myskills/hub.json", "--host", "0.0.0.0", "--port", tostring(var.relay_port)]
          env     = local.egress_env
          resources = {
            cpu    = 0.5
            memory = "1Gi"
          }
          volumeMounts = [{ volumeName = "configuration", mountPath = "/etc/myskills" }]
        }]
        volumes = [local.config_volume]
        scale   = { minReplicas = 1, maxReplicas = 2 }
      }
    }
  }
  sensitive_body = {
    properties = { configuration = { secrets = concat(local.config_secret, local.egress_secret) } }
  }
  sensitive_body_version = {
    "properties.configuration.secrets" = sha256(jsonencode(concat(local.config_secret, local.egress_secret)))
  }
  depends_on = [azurerm_role_assignment.pull, azurerm_private_dns_zone_virtual_network_link.registry_relay, azurerm_private_endpoint.private]
}

# -- hub -----------------------------------------------------------------------------------------------
resource "azapi_resource" "hub" {
  count     = var.deploy_apps ? 1 : 0
  type      = "Microsoft.App/containerApps@2024-03-01"
  name      = "${var.prefix}-hub"
  parent_id = azurerm_resource_group.missions.id
  location  = var.location
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.hub.id, azurerm_user_assigned_identity.pull.id]
  }
  body = {
    properties = {
      environmentId       = azurerm_container_app_environment.sessions.id
      workloadProfileName = "Consumption"
      configuration = {
        activeRevisionsMode = "Single"
        registries          = local.registries
        ingress = {
          external      = true
          transport     = "http"
          targetPort    = 8780
          allowInsecure = false
          # Liste blanche (hub_allowed_ips) : seules ces adresses joignent le hub, donc les sessions qu'il relaie.
          ipSecurityRestrictions = [for i, ip in var.hub_allowed_ips : {
            name           = "permis-${i}"
            ipAddressRange = ip
            action         = "Allow"
          }]
        }
      }
      template = {
        containers = [{
          name  = "hub"
          image = var.hub_image
          env   = concat(local.app_env, local.egress_env)
          resources = {
            cpu    = 0.5
            memory = "1Gi"
          }
          volumeMounts = [{ volumeName = "configuration", mountPath = "/etc/myskills" }]
        }]
        volumes = [local.config_volume]
        scale   = { minReplicas = 1, maxReplicas = 1 } # connexions gardées en mémoire : un seul réplica
      }
    }
  }
  sensitive_body = {
    properties = { configuration = { secrets = concat(local.config_secret, local.app_secrets, local.egress_secret) } }
  }
  sensitive_body_version = {
    "properties.configuration.secrets" = sha256(jsonencode(concat(local.config_secret, local.app_secrets, local.egress_secret)))
  }
  response_export_values = ["properties.configuration.ingress.fqdn"]
  depends_on             = [azurerm_role_assignment.pull, azurerm_role_assignment.hub]
}
