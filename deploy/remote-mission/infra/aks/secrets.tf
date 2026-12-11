# Secrets des missions (clé du hub, secret OAuth, jetons GitLab, clé LiteLLM, clé du relais de sortie) : rangés dans
# un Key Vault, lus par le cluster lui-même (module Secrets Store CSI d'AKS, identité de charge de travail du hub).
# Ni la CI ni OpenTofu ne les voient : le module crée le coffre vide, un administrateur y écrit les valeurs
# (az keyvault secret set, README), le chart les synchronise en Secrets Kubernetes (secretsStore). Rotation dans le
# coffre, reprise par le module toutes les 2 minutes (redémarrer le hub pour les variables d'environnement).

locals {
  secrets_key_vault_name = coalesce(var.secrets_key_vault_name,
  "${substr(var.prefix, 0, 13)}-sec-${substr(sha1(azurerm_resource_group.missions.id), 0, 6)}")
}

resource "azurerm_key_vault" "secrets" {
  name                       = local.secrets_key_vault_name
  location                   = azurerm_resource_group.missions.location
  resource_group_name        = azurerm_resource_group.missions.name
  tenant_id                  = data.azurerm_client_config.courant.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true # droits Azure RBAC, pas de stratégies d'accès
  purge_protection_enabled   = true
  soft_delete_retention_days = 7

  # Joignable depuis l'adresse de sortie du cluster (module CSI) et les plages des administrateurs seulement.
  network_acls {
    default_action = "Deny"
    bypass         = "None"
    ip_rules       = distinct(concat(["${azurerm_public_ip.egress.ip_address}/32"], coalesce(var.secrets_admin_ips, var.hub_allowed_ips)))
  }
}

# Identité du hub : lit les secrets du coffre, depuis son seul compte de service (fédération OIDC du cluster).
resource "azurerm_user_assigned_identity" "secrets" {
  name                = "${var.prefix}-secrets"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_federated_identity_credential" "secrets" {
  name                      = "hub"
  user_assigned_identity_id = azurerm_user_assigned_identity.secrets.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.missions.oidc_issuer_url
  subject                   = "system:serviceaccount:${replace(var.secrets_service_account, "/", ":")}"
}

resource "azurerm_role_assignment" "secrets_reader" {
  count                = var.assign_roles ? 1 : 0
  scope                = azurerm_key_vault.secrets.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.secrets.principal_id
}

# Les administrateurs du cluster écrivent les valeurs (jamais l'identité de la CI).
resource "azurerm_role_assignment" "secrets_officers" {
  for_each             = toset(var.assign_roles ? var.cluster_admin_object_ids : [])
  scope                = azurerm_key_vault.secrets.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = each.value
}
