output "cluster_name" {
  value = azurerm_kubernetes_cluster.missions.name
}

output "resource_group_name" {
  value = azurerm_resource_group.missions.name
}

# DNS : <hub> et *.<sessions_domain> vers cette adresse ; valeurs du chart : service du contrôleur d'Ingress.
output "ingress_ip" {
  value = azurerm_public_ip.ingress.ip_address
}

# À déclarer dans les listes blanches de LiteLLM et de GitLab.
output "egress_ip" {
  value = azurerm_public_ip.egress.ip_address
}

output "registry_server" {
  value = data.azurerm_container_registry.images.login_server
}

# Zone créée par le module : à poser chez le registraire du domaine parent (enregistrements NS de dns_zone_name).
output "dns_name_servers" {
  value = local.dns_zone.name_servers
}

output "hub_host" {
  value = "${var.hub_label}.${var.dns_zone_name}"
}

output "sessions_domain" {
  value = "${var.sessions_label}.${var.dns_zone_name}"
}

# Valeurs du chart pour cert-manager (solveur Azure DNS par identité de charge de travail).
output "cert_manager_client_id" {
  value = azurerm_user_assigned_identity.cert_manager.client_id
}

output "dns_zone_resource_group" {
  value = local.dns_zone.resource_group_name
}

output "subscription_id" {
  value = data.azurerm_client_config.courant.subscription_id
}

# Socle du cluster (ci/socle.sh) au format dotenv : variables de la commande de l'administrateur (README).
# Noms et adresses seulement, aucun secret.
output "socle_env" {
  value = join("\n", [
    "SOCLE_RESOURCE_GROUP=${azurerm_resource_group.missions.name}",
    "SOCLE_CLUSTER=${azurerm_kubernetes_cluster.missions.name}",
    "SOCLE_INGRESS_IP_NAME=${azurerm_public_ip.ingress.name}",
    "SOCLE_INGRESS_IP=${azurerm_public_ip.ingress.ip_address}",
    "SOCLE_ALLOWED_IPS=${join(",", var.hub_allowed_ips)}",
    "SOCLE_SUBSCRIPTION_ID=${data.azurerm_client_config.courant.subscription_id}",
    "SOCLE_DNS_ZONE=${local.dns_zone.name}",
    "SOCLE_DNS_ZONE_RG=${local.dns_zone.resource_group_name}",
    "SOCLE_CERT_MANAGER_CLIENT_ID=${azurerm_user_assigned_identity.cert_manager.client_id}",
    "SOCLE_HUB_HOST=${var.hub_label}.${var.dns_zone_name}",
    "SOCLE_SESSIONS_DOMAIN=${var.sessions_label}.${var.dns_zone_name}",
    "",
  ])
}

# Valeurs du chart (secretsStore) : coffre des secrets et identité du hub. Noms seulement, aucun secret.
output "secrets_store" {
  value = {
    keyVaultName = azurerm_key_vault.secrets.name
    tenantId     = data.azurerm_client_config.courant.tenant_id
    clientId     = azurerm_user_assigned_identity.secrets.client_id
  }
}
