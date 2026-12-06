# Missions à distance sur Azure Container Apps : infrastructure d'un groupe de ressources, reproductible, en OpenTofu.
#
#   tofu init -backend-config=backend.hcl
#   tofu apply -var-file=missions.tfvars.json -var deploy_apps=false   # 1er passage
#   (pousser les images dans le registre créé, sortie registry_server)
#   tofu apply -var-file=missions.tfvars.json                          # ensuite
#
# État dans un compte de stockage Azure (accès par Entra ID, sans clé partagée), chiffré par OpenTofu avant
# l'envoi : il contient les secrets du hub (hub_secrets, egress_secret, clés du compte). Clé de chiffrement RSA dans
# un Key Vault (fournisseur azure_vault) : rien à garder sur le poste. Sans TF_ENCRYPTION ni Key Vault, OpenTofu
# refuse d'écrire un état ou un plan en clair (enforced).

terraform {
  required_version = ">= 1.11.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 5.16.0"
    }
    # Politique de sécurité DNS (absente d'azurerm) et apps du hub et du relais (secret monté sous un nom choisi,
    # secrets en écriture seule, hors de l'état).
    azapi = {
      source  = "azure/azapi"
      version = "= 2.14.0"
    }
  }

  # Réglages dans backend.hcl (backend.example.hcl) : compte, conteneur, clé ; use_azuread_auth = true.
  backend "azurerm" {}

  encryption {
    key_provider "azure_vault" "etat" {
      vault_uri      = var.state_key_vault_uri
      vault_key_name = var.state_key_name
      key_length     = 32
    }
    method "aes_gcm" "etat" {
      keys = key_provider.azure_vault.etat
    }
    state {
      method   = method.aes_gcm.etat
      enforced = true
    }
    plan {
      method   = method.aes_gcm.etat
      enforced = true
    }
  }
}

provider "azurerm" {
  features {
    storage {
      data_plane_available = false # compte Azure Files sans accès public : rien par le plan de données
    }
  }
  storage_use_azuread = true
}

provider "azapi" {}
