variable "state_key_vault_uri" {
  description = "Key Vault de la clé de chiffrement de l'état (https://<nom>.vault.azure.net)."
  type        = string
}

variable "state_key_name" {
  description = "Nom de la clé RSA de chiffrement de l'état dans ce Key Vault."
  type        = string
  default     = "etat-missions"
}

variable "resource_group_name" {
  description = "Groupe de ressources créé pour l'environnement."
  type        = string
}

variable "location" {
  description = "Région Azure."
  type        = string
}

variable "prefix" {
  description = "Préfixe des noms de ressources (minuscules, chiffres, tirets ; 3 à 12 caractères)."
  type        = string
  default     = "myskills"
  validation {
    condition     = can(regex("^[a-z0-9-]{3,12}$", var.prefix))
    error_message = "prefix : 3 à 12 caractères parmi a-z, 0-9 et -."
  }
}

variable "sessions_vnet_cidr" {
  description = "Plage du réseau des sessions et du hub."
  type        = string
  default     = "10.40.0.0/22"
}

variable "sessions_subnet_cidr" {
  description = "Sous-réseau de l'environnement des sessions (/23 au moins conseillé : une adresse par réplica)."
  type        = string
  default     = "10.40.0.0/23"
}

variable "private_link_subnet_cidr" {
  description = "Sous-réseau des liens privés (registre, stockage) : ni Internet ni service Azure partagé pour les sessions."
  type        = string
  default     = "10.40.2.0/27"
}

variable "hub_allowed_ips" {
  description = "Liste blanche des adresses (CIDR, IPv4) qui joignent le hub et, par lui, les sessions : restrictions d'IP de l'ingress du hub et source de la règle d'entrée du NSG. Vide : tout Internet (authentification GitLab seule)."
  type        = list(string)
  default     = []
  validation {
    condition     = alltrue([for ip in var.hub_allowed_ips : can(cidrhost(ip, 0)) && !can(regex(":", ip))]) && length(var.hub_allowed_ips) <= 100
    error_message = "hub_allowed_ips : 100 plages IPv4 au plus, en notation CIDR (203.0.113.10/32)."
  }
}

variable "existing_registry" {
  description = "Registre (ACR Premium) existant où la CI pousse les images, à la place de celui que crée le module : nom et groupe de ressources. Le module y ajoute le lien privé des sessions et le droit AcrPull de l'identité de tirage, sans changer ses règles réseau. null : registre créé par le module."
  type = object({
    name                = string
    resource_group_name = string
  })
  default = null
}

variable "registry_allowed_ips" {
  description = "Adresses (CIDR) autorisées à pousser dans le registre : poste ou CI qui construit les images."
  type        = list(string)
  default     = []
}

variable "relay_vnet_cidr" {
  description = "Plage du réseau du relais de sortie."
  type        = string
  default     = "10.41.0.0/24"
}

variable "relay_subnet_cidr" {
  description = "Sous-réseau de l'environnement du relais (/27 au moins)."
  type        = string
  default     = "10.41.0.0/27"
}

variable "gitlab_cidrs" {
  description = "Plages de GitLab joignables en direct par le hub et les sessions (Private Link ou adresses fixes), port 443."
  type        = list(string)
  validation {
    condition     = length(var.gitlab_cidrs) > 0
    error_message = "gitlab_cidrs : au moins une plage."
  }
}

variable "llm_cidrs" {
  description = "Plages des modèles joignables en direct (Private Link de LiteLLM ou de Foundry), port 443. Vide : modèles par le relais."
  type        = list(string)
  default     = []
}

variable "allowed_domains" {
  description = "Domaines résolus par le DNS des sessions et du hub (GitLab, LiteLLM ou Foundry...), sous-domaines compris. Ceux d'Azure (platform_domains) s'y ajoutent."
  type        = list(string)
}

variable "platform_domains" {
  description = "Domaines d'Azure nécessaires à Container Apps (plateforme, images de Microsoft, identité, ARM). Zones tenues par Microsoft : une requête n'y atteint pas de serveur tiers. Registre et stockage s'ajoutent par leur nom exact."
  type        = list(string)
  default = [
    "azmk8s.io",
    "azurecontainerapps.io",
    "azurecontainerapps.dev",
    "mcr.microsoft.com",
    "data.mcr.microsoft.com",
    "microsoftonline.com",
    "identity.azure.net",
    "management.azure.com",
  ]
}

variable "storage_suffix" {
  description = "Suffixe des comptes de stockage du cloud Azure visé."
  type        = string
  default     = "core.windows.net"
}

variable "dns_default_action" {
  description = "Block (défaut) : tout nom hors liste est refusé. Alert : seulement journalisé, pour diagnostiquer un premier déploiement ; à remettre à Block ensuite."
  type        = string
  default     = "Block"
  validation {
    condition     = contains(["Block", "Alert"], var.dns_default_action)
    error_message = "dns_default_action : Block ou Alert."
  }
}

variable "deploy_apps" {
  description = "false au premier passage : réseau, registre, stockage et identités seulement, le temps de pousser les images ; true ensuite (hub et relais)."
  type        = bool
  default     = true
}

variable "hub_image" {
  description = "Image du hub (Dockerfile.service), aussi celle du relais de sortie."
  type        = string
  default     = ""
}

variable "hub_config" {
  description = "Configuration du hub (hub.json) sans ce que fournit l'infrastructure : hub.backend (kind aca, image, gate_image...), missions, discovery, egress (catalog...)."
  type        = any
}

variable "hub_secrets" {
  description = "Secrets du hub, variable -> valeur : HUB_SECRET, HUB_GITLAB_SECRET, GITLAB_ACCESS_TOKEN et ceux nommés par session_secrets."
  type        = map(string)
  sensitive   = true
}

variable "egress_secret" {
  description = "Clé des jetons de sortie (EGRESS_SECRET), 32 caractères au moins, distincte de HUB_SECRET. Vide : pas de relais de sortie."
  type        = string
  default     = ""
  sensitive   = true
  validation {
    condition     = var.egress_secret == "" || length(var.egress_secret) >= 32
    error_message = "egress_secret : vide ou 32 caractères au moins."
  }
}

variable "relay_port" {
  description = "Port du relais de sortie."
  type        = number
  default     = 3128
}
