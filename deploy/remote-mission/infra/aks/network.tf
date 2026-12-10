# Réseau du cluster : un VNet, le sous-réseau des nœuds et son NSG, deux IP publiques fixes.
#
#   - entrée : une seule adresse publique, celle de l'Ingress (hub et *.<sessions_domain>), en 443 et seulement
#     depuis hub_allowed_ips. Le NSG du sous-réseau s'ajoute à celui qu'AKS pose sur les nœuds : une connexion doit
#     passer les deux. Les sessions n'ont aucune adresse à elles : le hub les relaie.
#   - sortie : une adresse fixe (outbound du load balancer), à déclarer côté LiteLLM et GitLab s'ils filtrent.
#     Les nœuds ont besoin des services d'AKS (images, mises à jour, identité) : la sortie des pods est fermée par
#     les NetworkPolicy du chart (Cilium), pas par ce NSG.
#   - API Kubernetes : privée (point de terminaison privé dans ce réseau), jamais exposée.

resource "azurerm_resource_group" "missions" {
  name     = var.resource_group_name
  location = var.location
}

resource "azurerm_virtual_network" "cluster" {
  name                = "${var.prefix}-vnet"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
  address_space       = [var.vnet_cidr]
}

resource "azurerm_subnet" "nodes" {
  name                 = "noeuds"
  resource_group_name  = azurerm_resource_group.missions.name
  virtual_network_name = azurerm_virtual_network.cluster.name
  address_prefixes     = [var.nodes_subnet_cidr]
}

resource "azurerm_network_security_group" "nodes" {
  name                = "${var.prefix}-noeuds"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name

  # Hub et sessions : 443 depuis la liste blanche ; vide, depuis Internet (connexion GitLab seule).
  security_rule {
    name                       = "entree-hub"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_address_prefixes    = length(var.hub_allowed_ips) > 0 ? var.hub_allowed_ips : null
    source_address_prefix      = length(var.hub_allowed_ips) > 0 ? null : "Internet"
    source_port_range          = "*"
    destination_address_prefix = azurerm_public_ip.ingress.ip_address
    destination_port_range     = "443"
  }

  # Sondes du load balancer : sans elles, l'Ingress est retiré du pool.
  security_rule {
    name                       = "sondes-load-balancer"
    priority                   = 200
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "*"
    source_address_prefix      = "AzureLoadBalancer"
    source_port_range          = "*"
    destination_address_prefix = "*"
    destination_port_range     = "*"
  }

  # Tout autre accès depuis Internet refusé (80 compris : certificats par DNS-01, pas de défi HTTP).
  security_rule {
    name                       = "refus-internet"
    priority                   = 4000
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_address_prefix      = "Internet"
    source_port_range          = "*"
    destination_address_prefix = "*"
    destination_port_range     = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "nodes" {
  subnet_id                 = azurerm_subnet.nodes.id
  network_security_group_id = azurerm_network_security_group.nodes.id
}

# Adresse de l'Ingress : fixe, gardée si le Service du contrôleur est recréé ; DNS du hub et de *.<sessions_domain>.
resource "azurerm_public_ip" "ingress" {
  name                = "${var.prefix}-entree"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
  allocation_method   = "Static"
  sku                 = "Standard"
}

# Adresse de sortie des nœuds : fixe, déclarable dans les listes blanches de LiteLLM et de GitLab.
resource "azurerm_public_ip" "egress" {
  name                = "${var.prefix}-sortie"
  location            = azurerm_resource_group.missions.location
  resource_group_name = azurerm_resource_group.missions.name
  allocation_method   = "Static"
  sku                 = "Standard"
}
