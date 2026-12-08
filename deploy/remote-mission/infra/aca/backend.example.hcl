# Copier en backend.hcl (ignoré par git), puis : TF_HTTP_PASSWORD=<jeton> tofu init -backend-config=backend.hcl
# État géré par GitLab (Opérer > État Terraform du projet) : <projet> = identifiant numérique du projet GitLab,
# missions-aca = nom de l'état. Jeton : personnel ou de projet, portée api, rôle Maintainer (verrouiller l'état) ;
# donné par TF_HTTP_PASSWORD, jamais écrit ici. En CI, rien à remplir : le job utilise CI_JOB_TOKEN.
address        = "https://gitlab.exemple.fr/api/v4/projects/<projet>/terraform/state/missions-aca"
lock_address   = "https://gitlab.exemple.fr/api/v4/projects/<projet>/terraform/state/missions-aca/lock"
unlock_address = "https://gitlab.exemple.fr/api/v4/projects/<projet>/terraform/state/missions-aca/lock"
lock_method    = "POST"
unlock_method  = "DELETE"
username       = "<identifiant GitLab>"
retry_wait_min = 5
