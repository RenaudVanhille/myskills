# Deux réseaux appairés :
#   - sessions : environnement Container Apps du hub et des sessions (sous-réseau délégué, NSG en liste blanche :
#     GitLab, modèles, relais de sortie, Azure ; Internet refusé), politique de sécurité DNS (seuls les domaines
#     permis se résolvent, le reste est bloqué : pas de fuite par requête DNS) ;
#   - relais : environnement interne du relais de sortie (egress_proxy.py, ingress TCP sur une adresse fixe), seul à
#     sortir sur Internet en 443 et à résoudre tous les noms (il applique la liste de chaque mission).

data "azurerm_client_config" "courant" {}

locals {
  egress = nonsensitive(var.egress_secret != "")
  suffix = substr(sha256("${data.azurerm_client_config.courant.subscription_id}/${var.resource_group_name}"), 0, 13)
  names = {
    logs        = "${var.prefix}-logs"
    registry    = substr("${replace(var.prefix, "-", "")}${local.suffix}", 0, min(50, length("${replace(var.prefix, "-", "")}${local.suffix}")))
    storage     = substr("${replace(var.prefix, "-", "")}f${local.suffix}", 0, min(24, length("${replace(var.prefix, "-", "")}f${local.suffix}")))
    sessionsEnv = "${var.prefix}-sessions"
    relayEnv    = "${var.prefix}-relais"
  }
  registry_name = var.existing_registry == null ? local.names.registry : var.existing_registry.name
  private_names = [
    "${local.registry_name}.azurecr.io",
    "${local.registry_name}.${var.location}.data.azurecr.io",
    "privatelink.azurecr.io",
    "${local.names.storage}.file.${var.storage_suffix}",
    "privatelink.file.${var.storage_suffix}",
  ]

  # Ni Storage, ni AzureContainerRegistry, ni AzureMonitor : registre et stockage par liens privés, journaux par la
  # plateforme (diagnostics) ; sinon une session pourrait écrire dans un compte ou un registre d'un tiers. Restent
  # ARM et Entra ID (identité du hub, tirage des images) : voir « Limites » du README.
  platform_rules = [
    { name = "mcr", tag = "MicrosoftContainerRegistry" },
    { name = "frontdoor-mcr", tag = "AzureFrontDoor.FirstParty" },
    { name = "entra-id", tag = "AzureActiveDirectory" },
    { name = "arm", tag = "AzureResourceManager" },
  ]

  sessions_rules = concat(
    [
      { name = "entree-hub-https", priority = 100, direction = "Inbound", access = "Allow", protocol = "Tcp", source = length(var.hub_allowed_ips) > 0 ? null : "Internet", sources = length(var.hub_allowed_ips) > 0 ? var.hub_allowed_ips : null, destination = var.sessions_subnet_cidr, ports = ["80", "443"] },
      { name = "sortie-sous-reseau", priority = 100, direction = "Outbound", access = "Allow", protocol = "*", source = var.sessions_subnet_cidr, destination = var.sessions_subnet_cidr, port = "*" },
      { name = "sortie-liens-prives", priority = 105, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.sessions_subnet_cidr, destination = var.private_link_subnet_cidr, ports = ["443", "445"] },
      { name = "sortie-relais", priority = 110, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.sessions_subnet_cidr, destination = var.relay_subnet_cidr, port = tostring(var.relay_port) },
      { name = "sortie-gitlab", priority = 120, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.sessions_subnet_cidr, destinations = var.gitlab_cidrs, port = "443" },
    ],
    length(var.llm_cidrs) == 0 ? [] : [
      { name = "sortie-modeles", priority = 130, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.sessions_subnet_cidr, destinations = var.llm_cidrs, port = "443" },
    ],
    [for i, rule in local.platform_rules :
      { name = "sortie-${rule.name}", priority = 200 + i * 10, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.sessions_subnet_cidr, destination = rule.tag, ports = ["443"] }
    ],
    [
      { name = "refus-reseau-interne", priority = 4000, direction = "Outbound", access = "Deny", protocol = "*", source = "*", destination = "VirtualNetwork", port = "*" },
      { name = "refus-internet", priority = 4010, direction = "Outbound", access = "Deny", protocol = "*", source = "*", destination = "Internet", port = "*" },
    ],
  )

  relay_rules = [
    { name = "entree-sessions", priority = 100, direction = "Inbound", access = "Allow", protocol = "Tcp", source = var.sessions_subnet_cidr, destination = var.relay_subnet_cidr, port = tostring(var.relay_port) },
    { name = "refus-entree-reseau", priority = 4000, direction = "Inbound", access = "Deny", protocol = "*", source = "Internet", destination = "*", port = "*" },
    { name = "sortie-sous-reseau", priority = 100, direction = "Outbound", access = "Allow", protocol = "*", source = var.relay_subnet_cidr, destination = var.relay_subnet_cidr, port = "*" },
    { name = "sortie-registre-prive", priority = 150, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.relay_subnet_cidr, destination = var.private_link_subnet_cidr, port = "443" },
    { name = "refus-reseau-interne", priority = 200, direction = "Outbound", access = "Deny", protocol = "*", source = "*", destination = var.sessions_vnet_cidr, port = "*" },
    { name = "sortie-internet-https", priority = 300, direction = "Outbound", access = "Allow", protocol = "Tcp", source = var.relay_subnet_cidr, destination = "Internet", port = "443" },
    { name = "refus-internet", priority = 4000, direction = "Outbound", access = "Deny", protocol = "*", source = "*", destination = "Internet", port = "*" },
  ]
}

resource "azurerm_resource_group" "missions" {
  name     = var.resource_group_name
  location = var.location
}

# -- journaux ------------------------------------------------------------------------------------------
resource "azurerm_log_analytics_workspace" "logs" {
  name                = local.names.logs
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

# -- réseau des sessions -------------------------------------------------------------------------------
resource "azurerm_network_security_group" "sessions" {
  name                = "${var.prefix}-sessions-nsg"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name

  dynamic "security_rule" {
    for_each = local.sessions_rules
    content {
      name                         = security_rule.value.name
      priority                     = security_rule.value.priority
      direction                    = security_rule.value.direction
      access                       = security_rule.value.access
      protocol                     = security_rule.value.protocol
      source_address_prefix        = security_rule.value.source
      source_address_prefixes      = try(security_rule.value.sources, null)
      source_port_range            = "*"
      destination_address_prefix   = try(security_rule.value.destination, null)
      destination_address_prefixes = try(security_rule.value.destinations, null)
      destination_port_range       = try(security_rule.value.port, null)
      destination_port_ranges      = try(security_rule.value.ports, null)
    }
  }
}

resource "azurerm_virtual_network" "sessions" {
  name                = "${var.prefix}-sessions-vnet"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name
  address_space       = [var.sessions_vnet_cidr]
}

resource "azurerm_subnet" "sessions" {
  name                 = "sessions"
  resource_group_name  = azurerm_resource_group.missions.name
  virtual_network_name = azurerm_virtual_network.sessions.name
  address_prefixes     = [var.sessions_subnet_cidr]
  delegation {
    name = "aca"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet_network_security_group_association" "sessions" {
  subnet_id                 = azurerm_subnet.sessions.id
  network_security_group_id = azurerm_network_security_group.sessions.id
}

resource "azurerm_subnet" "private_links" {
  name                              = "liens-prives"
  resource_group_name               = azurerm_resource_group.missions.name
  virtual_network_name              = azurerm_virtual_network.sessions.name
  address_prefixes                  = [var.private_link_subnet_cidr]
  private_endpoint_network_policies = "Enabled"
}

# -- réseau du relais de sortie ------------------------------------------------------------------------
resource "azurerm_network_security_group" "relay" {
  count               = local.egress ? 1 : 0
  name                = "${var.prefix}-relais-nsg"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name

  dynamic "security_rule" {
    for_each = local.relay_rules
    content {
      name                       = security_rule.value.name
      priority                   = security_rule.value.priority
      direction                  = security_rule.value.direction
      access                     = security_rule.value.access
      protocol                   = security_rule.value.protocol
      source_address_prefix      = security_rule.value.source
      source_port_range          = "*"
      destination_address_prefix = security_rule.value.destination
      destination_port_range     = security_rule.value.port
    }
  }
}

resource "azurerm_virtual_network" "relay" {
  count               = local.egress ? 1 : 0
  name                = "${var.prefix}-relais-vnet"
  location            = var.location
  resource_group_name = azurerm_resource_group.missions.name
  address_space       = [var.relay_vnet_cidr]
}

resource "azurerm_subnet" "relay" {
  count                = local.egress ? 1 : 0
  name                 = "relais"
  resource_group_name  = azurerm_resource_group.missions.name
  virtual_network_name = azurerm_virtual_network.relay[0].name
  address_prefixes     = [var.relay_subnet_cidr]
  delegation {
    name = "aca"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet_network_security_group_association" "relay" {
  count                     = local.egress ? 1 : 0
  subnet_id                 = azurerm_subnet.relay[0].id
  network_security_group_id = azurerm_network_security_group.relay[0].id
}

resource "azurerm_virtual_network_peering" "sessions_to_relay" {
  count                        = local.egress ? 1 : 0
  name                         = "vers-relais"
  resource_group_name          = azurerm_resource_group.missions.name
  virtual_network_name         = azurerm_virtual_network.sessions.name
  remote_virtual_network_id    = azurerm_virtual_network.relay[0].id
  allow_virtual_network_access = true
  allow_forwarded_traffic      = false
}

resource "azurerm_virtual_network_peering" "relay_to_sessions" {
  count                        = local.egress ? 1 : 0
  name                         = "vers-sessions"
  resource_group_name          = azurerm_resource_group.missions.name
  virtual_network_name         = azurerm_virtual_network.relay[0].name
  remote_virtual_network_id    = azurerm_virtual_network.sessions.id
  allow_virtual_network_access = true
  allow_forwarded_traffic      = false
}

# -- DNS des sessions : liste blanche, le reste bloqué -------------------------------------------------
# Politique de sécurité DNS d'Azure, absente d'azurerm : azapi.
resource "azapi_resource" "dns_policy" {
  type      = "Microsoft.Network/dnsResolverPolicies@2025-05-01"
  name      = "${var.prefix}-dns"
  parent_id = azurerm_resource_group.missions.id
  location  = var.location
  body      = { properties = {} }
}

resource "azapi_resource" "dns_allowed" {
  type      = "Microsoft.Network/dnsResolverDomainLists@2025-05-01"
  name      = "${var.prefix}-dns-permis"
  parent_id = azurerm_resource_group.missions.id
  location  = var.location
  body = {
    properties = {
      domains = [for domain in distinct(concat(var.allowed_domains, var.platform_domains, local.private_names)) : endswith(domain, ".") ? domain : "${domain}."]
    }
  }
}

resource "azapi_resource" "dns_everything" {
  type      = "Microsoft.Network/dnsResolverDomainLists@2025-05-01"
  name      = "${var.prefix}-dns-tout"
  parent_id = azurerm_resource_group.missions.id
  location  = var.location
  body      = { properties = { domains = ["."] } }
}

resource "azapi_resource" "dns_allow_rule" {
  type      = "Microsoft.Network/dnsResolverPolicies/dnsSecurityRules@2025-05-01"
  name      = "permis"
  parent_id = azapi_resource.dns_policy.id
  location  = var.location
  body = {
    properties = {
      priority               = 100
      action                 = { actionType = "Allow" }
      dnsResolverDomainLists = [{ id = azapi_resource.dns_allowed.id }]
      dnsSecurityRuleState   = "Enabled"
    }
  }
}

resource "azapi_resource" "dns_block_rule" {
  type      = "Microsoft.Network/dnsResolverPolicies/dnsSecurityRules@2025-05-01"
  name      = "reste"
  parent_id = azapi_resource.dns_policy.id
  location  = var.location
  body = {
    properties = {
      priority               = 65000
      action                 = { actionType = var.dns_default_action }
      dnsResolverDomainLists = [{ id = azapi_resource.dns_everything.id }]
      dnsSecurityRuleState   = "Enabled"
    }
  }
}

resource "azapi_resource" "dns_link" {
  type      = "Microsoft.Network/dnsResolverPolicies/virtualNetworkLinks@2025-05-01"
  name      = "sessions"
  parent_id = azapi_resource.dns_policy.id
  location  = var.location
  body = {
    properties = { virtualNetwork = { id = azurerm_virtual_network.sessions.id } }
  }
  depends_on = [azapi_resource.dns_allow_rule, azapi_resource.dns_block_rule]
}

resource "azurerm_monitor_diagnostic_setting" "dns" {
  name                       = "journaux"
  target_resource_id         = azapi_resource.dns_policy.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.logs.id
  enabled_log {
    category_group = "allLogs"
  }
}
