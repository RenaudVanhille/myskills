# Plan sans Azure (fournisseurs simulés) avec exemple.tfvars.json : tofu test -var-file=exemple.tfvars.json
mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions"
    }
  }
  mock_resource "azurerm_virtual_network" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/virtualNetworks/vnet"
    }
  }
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/virtualNetworks/vnet/subnets/sous-reseau"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/networkSecurityGroups/nsg"
    }
  }
  mock_resource "azurerm_private_dns_zone" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/privateDnsZones/privatelink.azurecr.io"
    }
  }
  mock_resource "azurerm_container_registry" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.ContainerRegistry/registries/registre"
      login_server = "registre.azurecr.io"
    }
  }
  mock_resource "azurerm_storage_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Storage/storageAccounts/fichiers"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.ManagedIdentity/userAssignedIdentities/identite"
      principal_id = "11111111-1111-1111-1111-111111111111"
      client_id    = "11111111-1111-1111-1111-111111111111"
    }
  }
  mock_resource "azurerm_role_definition" {
    defaults = {
      role_definition_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/roleDefinitions/11111111-1111-1111-1111-111111111111"
    }
  }
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.OperationalInsights/workspaces/journaux"
    }
  }
  mock_resource "azurerm_container_app_environment" {
    defaults = {
      id                = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.App/managedEnvironments/env"
      static_ip_address = "10.41.0.4"
    }
  }
  mock_data "azurerm_container_registry" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-registres/providers/Microsoft.ContainerRegistry/registries/acrexistant"
      login_server = "acrexistant.azurecr.io"
    }
  }
  mock_data "azurerm_client_config" {
    defaults = {
      subscription_id = "00000000-0000-0000-0000-000000000000"
    }
  }
}
mock_provider "azapi" {
  mock_resource "azapi_resource" {
    defaults = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/dnsResolverPolicies/dns"
      output = { properties = { configuration = { ingress = { fqdn = "myskills-hub.exemple.azurecontainerapps.io" } } } }
    }
  }
}

variables {
  state_key_vault_uri = "https://exemple.vault.azure.net"
}

run "plan" {
  command = plan

  assert {
    condition     = length(azapi_resource.hub) == 1 && length(azapi_resource.relay) == 1
    error_message = "hub et relais attendus"
  }
  # Sessions : réseau interne puis Internet refusés en dernier, aucune sortie partagée ouverte.
  assert {
    condition = length([for r in azurerm_network_security_group.sessions.security_rule : r if
    r.name == "refus-reseau-interne" && r.priority == 4000 && r.access == "Deny" && r.destination_address_prefix == "VirtualNetwork"]) == 1
    error_message = "NSG des sessions : réseau interne non refusé"
  }
  assert {
    condition = length([for r in azurerm_network_security_group.sessions.security_rule : r if
    r.name == "refus-internet" && r.priority == 4010 && r.access == "Deny" && r.destination_address_prefix == "Internet"]) == 1
    error_message = "NSG des sessions : Internet non refusé en dernier"
  }
  assert {
    condition = length([for r in azurerm_network_security_group.sessions.security_rule : r if
      r.access == "Allow" && r.direction == "Outbound" &&
    anytrue([for tag in ["Internet", "Storage", "AzureContainerRegistry", "AzureMonitor"] : startswith(coalesce(r.destination_address_prefix, "-"), tag)])]) == 0
    error_message = "NSG des sessions : sortie vers Internet ou un service partagé (Storage, registre, Azure Monitor) ouverte"
  }
  # Relais : pas de DNS vers Internet, réseau des sessions refusé.
  assert {
    condition     = length([for r in azurerm_network_security_group.relay[0].security_rule : r if r.destination_port_range == "53"]) == 0
    error_message = "relais : DNS vers Internet ouvert"
  }
  assert {
    condition = length([for r in azurerm_network_security_group.relay[0].security_rule : r if
    r.access == "Deny" && r.direction == "Outbound" && r.destination_address_prefix == var.sessions_vnet_cidr]) == 1
    error_message = "relais : réseau des sessions non refusé"
  }
  # DNS : liste permise, puis « . » bloqué à 65000 ; lien sur le réseau des sessions seulement.
  assert {
    condition     = azapi_resource.dns_everything.body.properties.domains == ["."] && azapi_resource.dns_block_rule.body.properties.priority == 65000 && azapi_resource.dns_block_rule.body.properties.action.actionType == "Block"
    error_message = "DNS : « . » non bloqué à 65000"
  }
  assert {
    condition     = contains(azapi_resource.dns_allowed.body.properties.domains, "gitlab.exemple.local.") && contains(azapi_resource.dns_allowed.body.properties.domains, "privatelink.azurecr.io.")
    error_message = "DNS : domaines permis incomplets"
  }
  # Registre et stockage fermés.
  assert {
    condition     = azurerm_container_registry.registry[0].admin_enabled == false && azurerm_container_registry.registry[0].network_rule_set[0].default_action == "Deny"
    error_message = "registre : compte admin ou réseau ouvert"
  }
  assert {
    condition     = azurerm_storage_account.files.public_network_access == "Disabled" && azurerm_storage_account.files.allow_nested_items_to_be_public == false
    error_message = "stockage : accès public"
  }
  # Secrets en écriture seule : ni dans le corps des apps, ni dans l'état.
  assert {
    condition     = !can(azapi_resource.hub[0].body.properties.configuration.secrets) && !can(azapi_resource.relay[0].body.properties.configuration.secrets)
    error_message = "apps : secrets dans le corps (gardés dans l'état)"
  }
  # hub.json complété par l'infrastructure.
  assert {
    condition     = jsondecode(output.hub_json).hub.backend.kind == "aca" && jsondecode(output.hub_json).hub.backend.registry.server == "registre.azurecr.io" && jsondecode(output.hub_json).egress.proxy == "http://10.41.0.4:3128"
    error_message = "hub.json : backend ou adresse du relais non complétés"
  }
}

run "sans_relais" {
  command = plan
  variables {
    egress_secret = ""
  }
  assert {
    condition     = length(azapi_resource.relay) == 0 && length(azurerm_virtual_network.relay) == 0 && try(jsondecode(output.hub_json).egress.proxy, "") != "http://10.41.0.4:3128"
    error_message = "sans egress_secret : relais créé ou adresse remplie"
  }
}

run "premier_passage" {
  command = plan
  variables {
    deploy_apps = false
  }
  assert {
    condition     = length(azapi_resource.hub) == 0 && length(azapi_resource.relay) == 0 && output.hub_fqdn == ""
    error_message = "deploy_apps = false : apps créées"
  }
}

run "registre_existant" {
  command = plan
  variables {
    existing_registry = { name = "acrexistant", resource_group_name = "rg-registres" }
  }
  assert {
    condition     = length(azurerm_container_registry.registry) == 0 && jsondecode(output.hub_json).hub.backend.registry.server == "acrexistant.azurecr.io" && output.registry_server == "acrexistant.azurecr.io"
    error_message = "existing_registry : registre créé ou hub.json sans le registre existant"
  }
  assert {
    condition     = azurerm_role_assignment.pull.scope == data.azurerm_container_registry.existing[0].id && azurerm_private_endpoint.private["registre"].private_service_connection[0].private_connection_resource_id == data.azurerm_container_registry.existing[0].id
    error_message = "existing_registry : tirage ou lien privé hors du registre existant"
  }
}

run "liste_blanche_hub" {
  command = plan
  variables {
    hub_allowed_ips = ["203.0.113.10/32", "198.51.100.0/24"]
  }
  assert {
    condition     = [for r in azapi_resource.hub[0].body.properties.configuration.ingress.ipSecurityRestrictions : r.ipAddressRange] == ["203.0.113.10/32", "198.51.100.0/24"] && alltrue([for r in azapi_resource.hub[0].body.properties.configuration.ingress.ipSecurityRestrictions : r.action == "Allow"])
    error_message = "hub_allowed_ips : ingress du hub sans la liste blanche"
  }
  assert {
    condition     = one([for r in azurerm_network_security_group.sessions.security_rule : r if r.name == "entree-hub-https"]).source_address_prefixes == toset(["203.0.113.10/32", "198.51.100.0/24"])
    error_message = "hub_allowed_ips : NSG encore ouvert à Internet en entrée"
  }
}

run "liste_blanche_invalide" {
  command = plan
  variables {
    hub_allowed_ips = ["2001:db8::/32"]
  }
  expect_failures = [var.hub_allowed_ips]
}

run "secret_court" {
  command = plan
  variables {
    egress_secret = "court"
  }
  expect_failures = [var.egress_secret]
}
