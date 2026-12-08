# Registre sans compte admin ni tirage anonyme, identité de tirage (AcrPull) ; stockage Azure Files des sessions
# (clé partagée exigée par les montages de Container Apps, réseau limité au sous-réseau des sessions) ; identité du
# hub avec un rôle personnalisé limité à ce que le hub appelle (apps, stockages de l'environnement, partages, clés
# du compte, étiquettes, attribution de l'identité de tirage), au lieu de Contributeur.

# -- registre, stockage, identités ---------------------------------------------------------------------
resource "azurerm_container_registry" "registry" {
  count                         = var.existing_registry == null ? 1 : 0
  name                          = local.names.registry
  location                      = var.location
  resource_group_name           = azurerm_resource_group.missions.name
  sku                           = "Premium" # lien privé et filtre d'adresses
  admin_enabled                 = false     # tirage par l'identité seulement ; tirage anonyme désactivé par défaut
  public_network_access_enabled = length(var.registry_allowed_ips) > 0
  network_rule_bypass_option    = "None"
  network_rule_set {
    default_action = "Deny"
    ip_rule = [for ip in var.registry_allowed_ips : {
      action   = "Allow"
      ip_range = ip
    }]
  }
}

# Registre existant (existing_registry) : ses règles réseau restent celles de son propriétaire ; les sessions le
# joignent par le lien privé ci-dessous, la CI par ce qu'il autorise.
data "azurerm_container_registry" "existing" {
  count               = var.existing_registry == null ? 0 : 1
  name                = var.existing_registry.name
  resource_group_name = var.existing_registry.resource_group_name
}

locals {
  registry = var.existing_registry == null ? {
    id           = azurerm_container_registry.registry[0].id
    name         = azurerm_container_registry.registry[0].name
    login_server = azurerm_container_registry.registry[0].login_server
    } : {
    id           = data.azurerm_container_registry.existing[0].id
    name         = data.azurerm_container_registry.existing[0].name
    login_server = data.azurerm_container_registry.existing[0].login_server
  }
}

resource "azurerm_user_assigned_identity" "pull" {
  name                = "${var.prefix}-tirage"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_role_assignment" "pull" {
  scope                = local.registry.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.pull.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_storage_account" "files" {
  name                            = local.names.storage
  location                        = var.location
  resource_group_name             = azurerm_resource_group.missions.name
  account_kind                    = "StorageV2"
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = true       # montages Azure Files de Container Apps (clé du compte, lue par le hub)
  public_network_access           = "Disabled" # partages par lien privé ; le hub les crée par ARM (plan de contrôle)
  network_rules {
    default_action = "Deny"
    bypass         = ["None"]
  }
}

locals {
  private_links = {
    registre = { id = local.registry.id, group = "registry", zone = "privatelink.azurecr.io" }
    fichiers = { id = azurerm_storage_account.files.id, group = "file", zone = "privatelink.file.${var.storage_suffix}" }
  }
}

resource "azurerm_private_dns_zone" "private" {
  for_each            = local.private_links
  name                = each.value.zone
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_private_dns_zone_virtual_network_link" "sessions" {
  for_each             = local.private_links
  name                 = "sessions"
  private_dns_zone_id  = azurerm_private_dns_zone.private[each.key].id
  virtual_network_id   = azurerm_virtual_network.sessions.id
  registration_enabled = false
}

resource "azurerm_private_dns_zone_virtual_network_link" "registry_relay" {
  count                = local.egress ? 1 : 0 # le relais tire son image du registre par le lien privé, à travers l'appairage
  name                 = "relais"
  private_dns_zone_id  = azurerm_private_dns_zone.private["registre"].id
  virtual_network_id   = azurerm_virtual_network.relay[0].id
  registration_enabled = false
}

resource "azurerm_private_endpoint" "private" {
  for_each            = local.private_links
  name                = "${var.prefix}-${each.key}-pe"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name
  subnet_id           = azurerm_subnet.private_links.id
  private_service_connection {
    name                           = each.key
    private_connection_resource_id = each.value.id
    subresource_names              = [each.value.group]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "defaut"
    private_dns_zone_ids = [azurerm_private_dns_zone.private[each.key].id]
  }
}

resource "azurerm_user_assigned_identity" "hub" {
  name                = "${var.prefix}-hub"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_role_definition" "hub" {
  name              = "Hub des missions à distance (${var.resource_group_name})"
  scope             = azurerm_resource_group.missions.id
  description       = "Sessions du hub myskills : apps Container Apps, stockages de l'environnement, partages Azure Files, clés du compte, étiquettes, attribution de l'identité de tirage. Rien d'autre."
  assignable_scopes = [azurerm_resource_group.missions.id]
  permissions {
    actions = [
      "Microsoft.App/containerApps/*",
      "Microsoft.App/managedEnvironments/read",
      "Microsoft.App/managedEnvironments/join/action",
      "Microsoft.App/managedEnvironments/storages/*",
      "Microsoft.Storage/storageAccounts/read",
      "Microsoft.Storage/storageAccounts/listKeys/action",
      "Microsoft.Storage/storageAccounts/fileServices/shares/*",
      "Microsoft.Resources/tags/*",
      "Microsoft.ManagedIdentity/userAssignedIdentities/assign/action",
    ]
    not_actions = []
  }
}

resource "azurerm_role_assignment" "hub" {
  scope              = azurerm_resource_group.missions.id
  role_definition_id = azurerm_role_definition.hub.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.hub.principal_id
  principal_type     = "ServicePrincipal"
}

# -- environnements ------------------------------------------------------------------------------------
resource "azurerm_container_app_environment" "sessions" {
  name                           = local.names.sessionsEnv
  location                       = var.location
  resource_group_name            = azurerm_resource_group.missions.name
  infrastructure_subnet_id       = azurerm_subnet.sessions.id
  internal_load_balancer_enabled = false           # le hub a un ingress public ; les sessions restent internes (créées par le hub)
  logs_destination               = "azure-monitor" # envoyés par la plateforme (diagnostics ci-dessous)
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
  depends_on = [
    azurerm_subnet_network_security_group_association.sessions,
    azapi_resource.dns_link,
    azurerm_private_endpoint.private,
    azurerm_private_dns_zone_virtual_network_link.sessions,
  ]
}

resource "azurerm_monitor_diagnostic_setting" "sessions_env" {
  name                       = "journaux"
  target_resource_id         = azurerm_container_app_environment.sessions.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.logs.id
  enabled_log {
    category_group = "allLogs"
  }
}

resource "azurerm_container_app_environment" "relay" {
  count                          = local.egress ? 1 : 0
  name                           = local.names.relayEnv
  location                       = var.location
  resource_group_name            = azurerm_resource_group.missions.name
  infrastructure_subnet_id       = azurerm_subnet.relay[0].id
  internal_load_balancer_enabled = true
  logs_destination               = "azure-monitor" # envoyés par la plateforme (diagnostics ci-dessous)
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
  depends_on = [azurerm_subnet_network_security_group_association.relay]
}

resource "azurerm_monitor_diagnostic_setting" "relay_env" {
  count                      = local.egress ? 1 : 0
  name                       = "journaux"
  target_resource_id         = azurerm_container_app_environment.relay[0].id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.logs.id
  enabled_log {
    category_group = "allLogs"
  }
}
