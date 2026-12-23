# Plan sans Azure (fournisseur simulé) avec exemple.tfvars.json : tofu test -var-file=exemple.tfvars.json
mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions"
    }
  }
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/virtualNetworks/vnet/subnets/noeuds"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/networkSecurityGroups/nsg"
    }
  }
  mock_resource "azurerm_public_ip" {
    defaults = {
      id         = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/publicIPAddresses/ip"
      ip_address = "198.51.100.7"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.ManagedIdentity/userAssignedIdentities/identite"
      principal_id = "11111111-1111-1111-1111-111111111111"
      client_id    = "11111111-1111-1111-1111-111111111111"
    }
  }
  mock_resource "azurerm_kubernetes_cluster" {
    defaults = {
      id              = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.ContainerService/managedClusters/myskills-aks"
      oidc_issuer_url = "https://oidc.exemple/"
    }
  }
  mock_resource "azurerm_key_vault" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.KeyVault/vaults/myskills-sec-abcdef"
    }
  }
  mock_resource "azurerm_dns_zone" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-missions/providers/Microsoft.Network/dnsZones/missions.exemple.fr"
      name_servers = ["ns1-01.azure-dns.com."]
    }
  }
  mock_data "azurerm_dns_zone" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-domaine/providers/Microsoft.Network/dnsZones/missions.exemple.fr"
    }
  }
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id       = "44444444-4444-4444-4444-444444444444"
      subscription_id = "00000000-0000-0000-0000-000000000000"
    }
  }
  mock_data "azurerm_container_registry" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-registre/providers/Microsoft.ContainerRegistry/registries/registreexemple"
      login_server = "registreexemple.azurecr.io"
    }
  }
}

run "plan" {
  command = apply

  assert {
    condition     = azurerm_kubernetes_cluster.missions.private_cluster_enabled && !azurerm_kubernetes_cluster.missions.private_cluster_public_fqdn_enabled
    error_message = "API du cluster exposée : cluster privé attendu, sans nom public"
  }
  assert {
    condition     = azurerm_kubernetes_cluster.missions.local_account_disabled && azurerm_kubernetes_cluster.missions.azure_active_directory_role_based_access_control[0].azure_rbac_enabled
    error_message = "comptes locaux du cluster actifs ou Azure RBAC absent"
  }
  assert {
    condition     = azurerm_kubernetes_cluster.missions.network_profile[0].network_policy == "cilium" && azurerm_kubernetes_cluster.missions.network_profile[0].network_plugin_mode == "overlay"
    error_message = "NetworkPolicy non appliquées (Cilium attendu)"
  }
  assert {
    condition     = azurerm_kubernetes_cluster.missions.sku_tier == "Free" && azurerm_kubernetes_cluster.missions.default_node_pool[0].auto_scaling_enabled && azurerm_kubernetes_cluster.missions.default_node_pool[0].min_count == 1
    error_message = "pool unique de 1 à N nœuds, offre Free, attendu"
  }
  assert {
    condition     = length(azurerm_kubernetes_cluster_node_pool.sessions) == 0
    error_message = "pool des sessions isolées créé sans être demandé"
  }
  assert {
    condition     = azurerm_kubernetes_cluster.missions.default_node_pool[0].node_public_ip_enabled == false
    error_message = "nœuds avec adresse publique"
  }
  assert {
    condition = length([for r in azurerm_network_security_group.nodes.security_rule : r if
    r.name == "entree-hub" && r.destination_port_range == "443" && contains(r.source_address_prefixes, "203.0.113.0/24") && length(r.source_address_prefixes) == 1]) == 1
    error_message = "entrée du hub : 443 depuis hub_allowed_ips seulement"
  }
  assert {
    condition = length([for r in azurerm_network_security_group.nodes.security_rule : r if
    r.access == "Deny" && r.direction == "Inbound" && r.source_address_prefix == "Internet" && r.priority > 100]) == 1
    error_message = "le reste d'Internet n'est pas refusé en entrée"
  }
  assert {
    condition     = azurerm_role_assignment.pull[0].role_definition_name == "AcrPull" && azurerm_role_assignment.pull[0].principal_id == azurerm_user_assigned_identity.kubelet.principal_id
    error_message = "identité des nœuds sans AcrPull sur le registre existant"
  }
  assert {
    condition     = azurerm_dns_a_record.sessions.name == "*.sessions" && azurerm_dns_a_record.hub.records == toset(["198.51.100.7"])
    error_message = "hub et *.sessions doivent pointer vers l'adresse de l'Ingress"
  }
  assert {
    condition     = azurerm_role_assignment.cert_manager_dns[0].scope == azurerm_dns_zone.missions[0].id && azurerm_federated_identity_credential.cert_manager.subject == "system:serviceaccount:cert-manager:cert-manager"
    error_message = "cert-manager : écriture limitée à la zone, depuis son seul compte de service"
  }
  assert {
    condition = (azurerm_key_vault.secrets.rbac_authorization_enabled && azurerm_key_vault.secrets.network_acls[0].default_action == "Deny"
      && contains(azurerm_key_vault.secrets.network_acls[0].ip_rules, "198.51.100.7/32")
      && contains(azurerm_key_vault.secrets.network_acls[0].ip_rules, "203.0.113.0/24")
    && length(azurerm_key_vault.secrets.name) <= 24)
    error_message = "coffre des secrets : RBAC, fermé sauf sortie du cluster et administrateurs, nom valide"
  }
  assert {
    condition = (azurerm_federated_identity_credential.secrets.subject == "system:serviceaccount:myskills:myskills"
      && azurerm_role_assignment.secrets_reader[0].role_definition_name == "Key Vault Secrets User"
      && length(azurerm_role_assignment.secrets_officers) == 1
    && azurerm_kubernetes_cluster.missions.key_vault_secrets_provider[0].secret_rotation_enabled)
    error_message = "coffre des secrets : lu par le seul compte de service du hub, écrit par les administrateurs, module CSI actif"
  }
  assert {
    condition     = length(azurerm_role_assignment.admins) == 1
    error_message = "administrateurs du cluster non attribués"
  }
  assert {
    condition = alltrue([for ligne in [
      "SOCLE_INGRESS_IP_NAME=myskills-entree", "SOCLE_ALLOWED_IPS=203.0.113.0/24", "SOCLE_DNS_ZONE=missions.exemple.fr",
      "SOCLE_DNS_ZONE_RG=rg-missions", "SOCLE_SESSIONS_DOMAIN=sessions.missions.exemple.fr",
    ] : contains(split("\n", output.socle_env), ligne)])
    error_message = "socle_env : sorties du socle (ci/socle.sh) incomplètes"
  }
}

run "sessions_isolees" {
  command = apply
  variables {
    sessions_vm_size = "Standard_D4ads_v6"
  }

  assert {
    condition = (azurerm_kubernetes_cluster_node_pool.sessions[0].workload_runtime == "KataVmIsolation"
      && azurerm_kubernetes_cluster_node_pool.sessions[0].os_sku == "AzureLinux"
    && azurerm_kubernetes_cluster_node_pool.sessions[0].node_public_ip_enabled == false)
    error_message = "pool des sessions isolées : Kata sur Azure Linux, sans adresse publique"
  }
}

run "sessions_isolees_sans_virtualisation" {
  command = plan
  variables {
    sessions_vm_size = "Standard_B4ms"
  }
  expect_failures = [var.sessions_vm_size]
}

run "sans_liste_blanche" {
  command = apply
  variables {
    hub_allowed_ips = []
  }

  assert {
    condition = length([for r in azurerm_network_security_group.nodes.security_rule : r if
    r.name == "entree-hub" && r.source_address_prefix == "Internet"]) == 1
    error_message = "sans liste blanche : 443 depuis Internet attendu"
  }
}

run "zone_existante" {
  command = apply
  variables {
    existing_dns_zone_resource_group = "rg-domaine"
  }

  assert {
    condition     = length(azurerm_dns_zone.missions) == 0 && azurerm_dns_a_record.hub.resource_group_name == "rg-domaine"
    error_message = "zone existante : enregistrements dans sa zone, aucune zone créée"
  }
  assert {
    condition     = azurerm_role_assignment.cert_manager_dns[0].scope == data.azurerm_dns_zone.existing[0].id
    error_message = "zone existante : cert-manager limité à cette zone"
  }
}

run "roles_hors_ci" {
  command = apply
  variables {
    assign_roles = false
  }

  assert {
    condition = (length(azurerm_role_assignment.cluster_network) + length(azurerm_role_assignment.cluster_kubelet)
      + length(azurerm_role_assignment.pull) + length(azurerm_role_assignment.cert_manager_dns) + length(azurerm_role_assignment.admins)
    + length(azurerm_role_assignment.secrets_reader) + length(azurerm_role_assignment.secrets_officers)) == 0
    error_message = "assign_roles = false : aucune attribution de rôle par le module"
  }
}
