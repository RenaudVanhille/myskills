# Cluster AKS privé : API sans adresse publique, comptes locaux désactivés (Entra ID et Azure RBAC), un pool unique
# (système et sessions) de node_min_count à node_max_count nœuds, Azure CNI Overlay avec Cilium (les NetworkPolicy
# du chart sont appliquées), offre Free (pas de frais de plan de contrôle). Arrêt et démarrage planifiés par la CI
# (ci/aks.sh) : un cluster arrêté ne coûte que ses disques et ses adresses.

data "azurerm_client_config" "courant" {}

data "azurerm_container_registry" "images" {
  name                = var.existing_registry.name
  resource_group_name = var.existing_registry.resource_group_name
}

# Identité du plan de contrôle : gère le load balancer et ses adresses dans ce groupe (réseau apporté).
resource "azurerm_user_assigned_identity" "cluster" {
  name                = "${var.prefix}-aks"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_role_assignment" "cluster_network" {
  count                = var.assign_roles ? 1 : 0
  scope                = azurerm_resource_group.missions.id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_user_assigned_identity.cluster.principal_id
}

# Identité des nœuds (kubelet), créée à part : AcrPull lui est donné avant le cluster, les premières images sont
# tirées sans attente ; le plan de contrôle doit pouvoir l'attribuer (Managed Identity Operator).
resource "azurerm_user_assigned_identity" "kubelet" {
  name                = "${var.prefix}-noeuds"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
}

resource "azurerm_role_assignment" "cluster_kubelet" {
  count                = var.assign_roles ? 1 : 0
  scope                = azurerm_user_assigned_identity.kubelet.id
  role_definition_name = "Managed Identity Operator"
  principal_id         = azurerm_user_assigned_identity.cluster.principal_id
}

# Images tirées par les nœuds depuis l'ACR existant, sans secret dans le cluster.
resource "azurerm_role_assignment" "pull" {
  count                            = var.assign_roles ? 1 : 0
  scope                            = data.azurerm_container_registry.images.id
  role_definition_name             = "AcrPull"
  principal_id                     = azurerm_user_assigned_identity.kubelet.principal_id
  skip_service_principal_aad_check = true
}

resource "azurerm_kubernetes_cluster" "missions" {
  name                = "${var.prefix}-aks"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
  node_resource_group = "${var.resource_group_name}-noeuds"
  dns_prefix          = var.prefix
  kubernetes_version  = var.kubernetes_version
  sku_tier            = "Free"

  private_cluster_enabled             = true
  private_dns_zone_id                 = "System"
  private_cluster_public_fqdn_enabled = false
  run_command_enabled                 = true # runCommand (az aks command invoke) : chart et socle sans joindre l'API
  local_account_disabled              = true
  role_based_access_control_enabled   = true

  azure_active_directory_role_based_access_control {
    azure_rbac_enabled = true
    tenant_id          = data.azurerm_client_config.courant.tenant_id
  }

  # Identité de charge de travail : cert-manager écrit dans la zone DNS (défi DNS-01), le hub lit le coffre des
  # secrets, sans secret.
  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  # Module Secrets Store CSI (secrets.tf) : secrets du coffre montés et synchronisés, rotation reprise.
  key_vault_secrets_provider {
    secret_rotation_enabled  = true
    secret_rotation_interval = "2m"
  }

  automatic_upgrade_channel    = "patch"
  node_os_upgrade_channel      = "NodeImage"
  image_cleaner_enabled        = true
  image_cleaner_interval_hours = 48

  maintenance_window_auto_upgrade {
    frequency   = "Weekly"
    interval    = 1
    day_of_week = var.maintenance_day
    start_time  = var.maintenance_start_time
    utc_offset  = var.maintenance_utc_offset
    duration    = 4
  }

  maintenance_window_node_os {
    frequency   = "Weekly"
    interval    = 1
    day_of_week = var.maintenance_day
    start_time  = var.maintenance_start_time
    utc_offset  = var.maintenance_utc_offset
    duration    = 4
  }

  default_node_pool {
    name                         = "principal"
    vm_size                      = var.node_vm_size
    vnet_subnet_id               = azurerm_subnet.nodes.id
    auto_scaling_enabled         = true
    min_count                    = var.node_min_count
    max_count                    = var.node_max_count
    os_disk_size_gb              = var.os_disk_size_gb
    os_sku                       = "AzureLinux"
    node_public_ip_enabled       = false
    only_critical_addons_enabled = false # pool unique : hub, Ingress et sessions
    temporary_name_for_rotation  = "rotation"

    upgrade_settings {
      max_surge = "1"
    }
  }

  # Pas de provisionnement automatique des nœuds (Karpenter) : l'autoscaler du pool suffit.
  node_provisioning_profile {
    mode = "Manual"
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.cluster.id]
  }

  kubelet_identity {
    client_id                 = azurerm_user_assigned_identity.kubelet.client_id
    object_id                 = azurerm_user_assigned_identity.kubelet.principal_id
    user_assigned_identity_id = azurerm_user_assigned_identity.kubelet.id
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    network_data_plane  = "cilium"
    network_policy      = "cilium"
    pod_cidr            = var.pod_cidr
    service_cidr        = var.service_cidr
    dns_service_ip      = cidrhost(var.service_cidr, 10)
    load_balancer_sku   = "standard"
    outbound_type       = "loadBalancer"

    load_balancer_profile {
      outbound_ip_address_ids = [azurerm_public_ip.egress.id]
    }
  }

  lifecycle {
    # Nombre de nœuds tenu par l'autoscaler, pas par OpenTofu.
    ignore_changes = [default_node_pool[0].node_count]
  }

  depends_on = [
    azurerm_role_assignment.cluster_network,
    azurerm_role_assignment.cluster_kubelet,
    azurerm_subnet_network_security_group_association.nodes,
  ]
}

# Sessions isolées, chacune dans sa machine virtuelle : la RuntimeClass kata-vm-isolation d'AKS n'envoie que les pods qui la
# demandent sur ces nœuds. Le hub et l'Ingress restent sur le pool principal.
resource "azurerm_kubernetes_cluster_node_pool" "sessions" {
  count                       = var.sessions_vm_size == null ? 0 : 1
  name                        = "sessions"
  kubernetes_cluster_id       = azurerm_kubernetes_cluster.missions.id
  mode                        = "User"
  vm_size                     = var.sessions_vm_size
  workload_runtime            = "KataVmIsolation"
  os_sku                      = "AzureLinux"
  vnet_subnet_id              = azurerm_subnet.nodes.id
  auto_scaling_enabled        = true
  min_count                   = 1
  max_count                   = var.sessions_node_max_count
  os_disk_size_gb             = var.os_disk_size_gb
  node_public_ip_enabled      = false
  temporary_name_for_rotation = "rotsessions"

  upgrade_settings {
    max_surge = "1"
  }

  lifecycle {
    ignore_changes = [node_count]
  }
}

resource "azurerm_role_assignment" "admins" {
  for_each             = toset(var.assign_roles ? var.cluster_admin_object_ids : [])
  scope                = azurerm_kubernetes_cluster.missions.id
  role_definition_name = "Azure Kubernetes Service RBAC Cluster Admin"
  principal_id         = each.value
}
