# Missions à distance sur AKS privé : cluster, réseau et accès au registre existant, reproductibles, en OpenTofu.
#
#   tofu init -backend-config=backend.hcl   # mot de passe : TF_HTTP_PASSWORD (jeton GitLab), jamais dans le fichier
#   tofu apply -var-file=missions.tfvars.json
#
# Puis le chart Helm (deploy/remote-mission/chart) par l'API d'Azure (runCommand) : l'API du cluster est privée,
# la CI ne la joint jamais directement (docs/missions-a-distance/exploitation/ci-gitlab.md).
#
# État géré par GitLab (backend http de l'API Terraform state de GitLab, verrou compris), chiffré par OpenTofu avant
# l'envoi. Clé de chiffrement RSA dans un Key Vault (fournisseur azure_vault) : rien à garder sur le poste. Sans clé,
# OpenTofu refuse d'écrire un état ou un plan en clair (enforced).

terraform {
  required_version = ">= 1.11.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 5.16.0"
    }
  }

  # Réglages dans backend.hcl (backend.example.hcl) ou, en CI, par les variables TF_HTTP_* (.gitlab-ci.yml).
  backend "http" {}

  encryption {
    key_provider "azure_vault" "etat" {
      vault_uri      = var.state_key_vault_uri
      vault_key_name = var.state_key_name
      key_length     = 32
      # Le fournisseur de clé ne lit pas ARM_USE_OIDC (contrairement à azurerm) : en CI, TF_VAR_state_use_oidc=true
      # et le jeton fédéré par ARM_OIDC_TOKEN (lu, lui) ; en local, Azure CLI (az login).
      use_oidc = var.state_use_oidc
      use_cli  = !var.state_use_oidc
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
  features {}
  storage_use_azuread = true
}
