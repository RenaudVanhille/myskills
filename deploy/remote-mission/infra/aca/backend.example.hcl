# Copier en backend.hcl (ignoré par git), puis : tofu init -backend-config=backend.hcl
# Compte créé une fois (README, « État chiffré ») : sans clé partagée, accès par Entra ID seulement.
resource_group_name  = "rg-missions-etat"
storage_account_name = "<compte de l'état>"
container_name       = "etat"
key                  = "missions-aca.tfstate"
use_azuread_auth     = true
