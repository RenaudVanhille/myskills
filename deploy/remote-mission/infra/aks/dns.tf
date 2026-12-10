# Zone DNS des missions, déléguée depuis le domaine parent : le hub et *.<sessions> y pointent vers l'Ingress, et
# cert-manager y pose les défis DNS-01 du certificat joker des sessions (renouvelé seul). Son identité n'a le droit
# d'écrire que dans cette zone, et seulement depuis son compte de service (identité de charge de travail, sans secret).

resource "azurerm_dns_zone" "missions" {
  count               = var.existing_dns_zone_resource_group == null ? 1 : 0
  name                = var.dns_zone_name
  resource_group_name = azurerm_resource_group.missions.name
}

# Zone déjà là (domaine acheté dans Azure : sa zone est créée avec lui).
data "azurerm_dns_zone" "existing" {
  count               = var.existing_dns_zone_resource_group == null ? 0 : 1
  name                = var.dns_zone_name
  resource_group_name = var.existing_dns_zone_resource_group
}

locals {
  dns_zone = var.existing_dns_zone_resource_group == null ? {
    id                  = azurerm_dns_zone.missions[0].id, name = azurerm_dns_zone.missions[0].name
    resource_group_name = azurerm_resource_group.missions.name, name_servers = azurerm_dns_zone.missions[0].name_servers
    } : {
    id                  = data.azurerm_dns_zone.existing[0].id, name = data.azurerm_dns_zone.existing[0].name
    resource_group_name = var.existing_dns_zone_resource_group, name_servers = data.azurerm_dns_zone.existing[0].name_servers
  }
}

resource "azurerm_dns_a_record" "hub" {
  name                = var.hub_label
  zone_name           = local.dns_zone.name
  resource_group_name = local.dns_zone.resource_group_name
  ttl                 = 300
  records             = [azurerm_public_ip.ingress.ip_address]
}

resource "azurerm_dns_a_record" "sessions" {
  name                = "*.${var.sessions_label}"
  zone_name           = local.dns_zone.name
  resource_group_name = local.dns_zone.resource_group_name
  ttl                 = 300
  records             = [azurerm_public_ip.ingress.ip_address]
}

resource "azurerm_user_assigned_identity" "cert_manager" {
  name                = "${var.prefix}-cert-manager"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_role_assignment" "cert_manager_dns" {
  count                = var.assign_roles ? 1 : 0
  scope                = local.dns_zone.id
  role_definition_name = "DNS Zone Contributor"
  principal_id         = azurerm_user_assigned_identity.cert_manager.principal_id
}

resource "azurerm_federated_identity_credential" "cert_manager" {
  name                      = "cert-manager"
  user_assigned_identity_id = azurerm_user_assigned_identity.cert_manager.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.missions.oidc_issuer_url
  subject                   = "system:serviceaccount:${replace(var.cert_manager_service_account, "/", ":")}"
}
