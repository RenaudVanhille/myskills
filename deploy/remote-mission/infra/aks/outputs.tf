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
