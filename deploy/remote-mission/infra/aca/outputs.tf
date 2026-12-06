output "hub_fqdn" {
  value = var.deploy_apps ? azapi_resource.hub[0].output.properties.configuration.ingress.fqdn : ""
}

output "registry_server" {
  value = azurerm_container_registry.registry.login_server
}

output "relay_address" {
  value = local.relay_address
}

output "sessions_environment" {
  value = azurerm_container_app_environment.sessions.name
}

output "storage_account" {
  value = azurerm_storage_account.files.name
}

output "hub_identity_client_id" {
  value = azurerm_user_assigned_identity.hub.client_id
}

# hub.json remis au hub et au relais, sans secret : tofu output -raw hub_json > hub.json, puis hub_server.py check.
output "hub_json" {
  value = jsonencode(local.final_config)
}
