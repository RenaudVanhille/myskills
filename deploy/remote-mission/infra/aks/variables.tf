variable "state_key_vault_uri" {
  description = "Key Vault de la clé de chiffrement de l'état (https://<nom>.vault.azure.net)."
  type        = string
}

variable "state_key_name" {
  description = "Nom de la clé RSA de chiffrement de l'état dans ce Key Vault."
  type        = string
  default     = "etat-missions"
}

variable "state_use_oidc" {
  description = "Clé de l'état lue avec le jeton fédéré (ARM_OIDC_TOKEN, CI GitLab) plutôt qu'avec Azure CLI (poste)."
  type        = bool
  default     = false
}

variable "resource_group_name" {
  description = "Groupe de ressources créé pour le cluster et son réseau."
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

variable "vnet_cidr" {
  description = "Plage du réseau du cluster."
  type        = string
  default     = "10.40.0.0/22"
}

variable "nodes_subnet_cidr" {
  description = "Sous-réseau des nœuds (Azure CNI Overlay : une adresse par nœud, les pods ont leur propre plage)."
  type        = string
  default     = "10.40.0.0/24"
}

variable "pod_cidr" {
  description = "Plage des pods (Overlay), hors du réseau Azure et de ses appairages."
  type        = string
  default     = "10.244.0.0/16"
}

variable "service_cidr" {
  description = "Plage des Services Kubernetes, hors du réseau Azure ; dns_service_ip en est la 10e adresse."
  type        = string
  default     = "172.16.0.0/16"
}

variable "kubernetes_version" {
  description = "Version mineure de Kubernetes (ex. 1.34) ; null : celle par défaut d'AKS. Les correctifs suivent seuls (automatic_upgrade_channel = patch)."
  type        = string
  default     = null
}

variable "node_vm_size" {
  description = "Taille des nœuds : un nœud porte le hub, l'Ingress, cert-manager et deux à trois sessions (1,4 Gio demandés, 4,5 Gio au plus chacune)."
  type        = string
  default     = "Standard_B4ms"
}

variable "node_min_count" {
  description = "Nœuds au moins (pool unique, système et sessions) ; AKS en garde au moins un tant que le cluster tourne."
  type        = number
  default     = 1
  validation {
    condition     = var.node_min_count >= 1
    error_message = "node_min_count : 1 au moins (pool système). Pour ne rien payer en calcul, arrêter le cluster (ci/aks.sh stop)."
  }
}

variable "node_max_count" {
  description = "Nœuds au plus, ajoutés par l'autoscaler quand des sessions ne trouvent plus de place."
  type        = number
  default     = 3
  validation {
    condition     = var.node_max_count >= var.node_min_count && var.node_max_count <= 20
    error_message = "node_max_count : entre node_min_count et 20."
  }
}

variable "sessions_vm_size" {
  description = "Taille des nœuds d'un second pool, où chaque session a sa propre machine virtuelle (Kata, sessions.runtimeClassName du chart) ; génération 2 avec virtualisation imbriquée, par exemple Standard_D4ads_v6. null : pas de second pool."
  type        = string
  default     = null
  validation {
    condition     = var.sessions_vm_size == null || !can(regex("^Standard_(B|[A-Z]+[0-9]+[a-z]*p)", var.sessions_vm_size))
    error_message = "sessions_vm_size : ni série B, ni Arm64 (pas de virtualisation imbriquée)."
  }
}

variable "sessions_node_max_count" {
  description = "Nœuds au plus du pool des sessions isolées (un au moins)."
  type        = number
  default     = 3
  validation {
    condition     = var.sessions_node_max_count >= 1 && var.sessions_node_max_count <= 20
    error_message = "sessions_node_max_count : de 1 à 20."
  }
}

variable "os_disk_size_gb" {
  description = "Disque système d'un nœud (images des sessions comprises : plusieurs Gio chacune)."
  type        = number
  default     = 64
}

variable "maintenance_day" {
  description = "Jour des mises à jour automatiques (correctifs Kubernetes, image des nœuds), à une heure où le cluster tourne."
  type        = string
  default     = "Wednesday"
  validation {
    condition     = contains(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], var.maintenance_day)
    error_message = "maintenance_day : jour de la semaine en anglais (Monday... Sunday)."
  }
}

variable "maintenance_start_time" {
  description = "Début de la fenêtre de mise à jour (HH:mm, heure de maintenance_utc_offset), quatre heures."
  type        = string
  default     = "12:00"
}

variable "maintenance_utc_offset" {
  description = "Décalage horaire de la fenêtre de mise à jour."
  type        = string
  default     = "+01:00"
}

variable "hub_allowed_ips" {
  description = "Liste blanche des adresses (CIDR, IPv4) qui joignent le hub et, par lui, les sessions : règle d'entrée du NSG des nœuds, port 443. Vide : tout Internet (authentification GitLab seule)."
  type        = list(string)
  default     = []
  validation {
    condition     = alltrue([for ip in var.hub_allowed_ips : can(cidrhost(ip, 0)) && !can(regex(":", ip))]) && length(var.hub_allowed_ips) <= 100
    error_message = "hub_allowed_ips : 100 plages IPv4 au plus, en notation CIDR (203.0.113.10/32)."
  }
}

variable "existing_registry" {
  description = "Registre (ACR) existant où la CI pousse les images : nom et groupe de ressources. Le module donne AcrPull à l'identité des nœuds, sans changer ses règles réseau."
  type = object({
    name                = string
    resource_group_name = string
  })
}

variable "cluster_admin_object_ids" {
  description = "Identifiants d'objet Entra ID (personnes ou groupes) administrateurs du cluster (rôle Azure Kubernetes Service RBAC Cluster Admin) : installation du socle par az aks command invoke, dépannage. Comptes locaux désactivés."
  type        = list(string)
  default     = []
}

variable "assign_roles" {
  description = "Le module attribue lui-même les rôles (réseau et identité des nœuds au plan de contrôle, AcrPull, DNS Zone Contributor à cert-manager, administrateurs du cluster). false : un administrateur les pose une fois à la main (README) et l'identité qui déploie n'a aucun droit d'attribution de rôles."
  type        = bool
  default     = true
}

variable "secrets_key_vault_name" {
  description = "Nom du Key Vault des secrets des missions (unique dans Azure, 3 à 24 caractères) ; défaut : <prefix>-sec-<6 caractères tirés du groupe>."
  type        = string
  default     = null
  validation {
    condition     = var.secrets_key_vault_name == null || can(regex("^[a-zA-Z][a-zA-Z0-9-]{1,22}[a-zA-Z0-9]$", var.secrets_key_vault_name))
    error_message = "secrets_key_vault_name : 3 à 24 lettres, chiffres ou tirets, commençant par une lettre."
  }
}

variable "secrets_admin_ips" {
  description = "Plages IPv4 (CIDR) d'où les administrateurs écrivent dans le coffre des secrets, en plus de l'adresse de sortie du cluster ; défaut : hub_allowed_ips."
  type        = list(string)
  default     = null
}

variable "secrets_service_account" {
  description = "Compte de service du hub (namespace/nom), seul à lire le coffre des secrets : release Helm myskills dans le namespace myskills par défaut."
  type        = string
  default     = "myskills/myskills"
}

variable "dns_zone_name" {
  description = "Zone Azure DNS créée et déléguée depuis le domaine parent (NS de la sortie dns_name_servers à poser chez le registraire, ex. OVH) : hub et sessions y sont publiés."
  type        = string
  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]*[a-z0-9])?\\.)+[a-z]{2,}$", var.dns_zone_name))
    error_message = "dns_zone_name : nom de domaine en minuscules (missions.exemple.fr)."
  }
}

variable "hub_label" {
  description = "Nom du hub dans la zone : <hub_label>.<dns_zone_name> (hub.url du chart)."
  type        = string
  default     = "hub"
}

variable "sessions_label" {
  description = "Domaine des sessions dans la zone : *.<sessions_label>.<dns_zone_name> (hub.sessionsDomain du chart)."
  type        = string
  default     = "sessions"
}

variable "cert_manager_service_account" {
  description = "Compte de service de cert-manager (namespace/nom), seul autorisé à écrire dans la zone DNS (défi DNS-01, identité de charge de travail)."
  type        = string
  default     = "cert-manager/cert-manager"
  validation {
    condition     = can(regex("^[a-z0-9-]+/[a-z0-9-]+$", var.cert_manager_service_account))
    error_message = "cert_manager_service_account : namespace/nom."
  }
}

variable "existing_dns_zone_resource_group" {
  description = "Groupe de ressources d'une zone Azure DNS déjà là (domaine acheté dans Azure, App Service Domain) : le module y ajoute ses enregistrements au lieu de créer la zone. null : zone créée par le module, à déléguer."
  type        = string
  default     = null
}
