# Déployer les missions à distance (hub GitLab, Kubernetes : AKS privé ou cluster existant)

Les missions myskills menées à distance : une mission vit dans son dépôt GitLab ; l'utilisateur se
connecte au hub avec son compte GitLab, ouvre sa session de la mission et travaille avec l'agent dans
OpenCode web, comme en local, sans rien installer. Côté utilisateur, tout est expliqué, écran par écran, dans le
[guide de l'utilisateur](../../docs/missions-a-distance/utilisation/README.md). Ce n'est pas un skill (aucun agent ne s'en sert) :
c'est un service et son déploiement, gardés hors de `skills/`, donc jamais copiés par
`install.py sync` sur les postes ni dans les sessions.

| Fichier | Rôle |
| --- | --- |
| `service/` | le hub (`hub_server.py`), la porte des sessions (`session_entry.py`), backends `static` et `kubernetes` derrière une interface commune (`lib/backends.py`), `contract.json` |
| `Dockerfile` | images des sessions : base commune (OpenCode, porte de la session) et une cible par couche (`myskills`, lourde, par défaut ; `bmad`, légère) |
| `layers/` | couches des sessions : un manifeste par méthode (`layers/<id>/layer.json`, schéma `layers/layer.schema.json`) |
| `Dockerfile.service` | image du hub : Python et les scripts (légère) |
| `chart/` | chart Helm : hub, sessions (RBAC, quota, préchargement), NetworkPolicy ; un objet Kubernetes par fichier de `templates/` (vérifié par les tests) |
| `dev/` | dev local docker-compose : GitLab simulé, hub, une session par méthode (myskills, BMAD), LLM simulé ; `dev/k8s/` : même chose sur un cluster local |
| `socle/` | socle du cluster AKS : valeurs de Traefik et de cert-manager (images par empreinte) |
| `infra/aks/` | cluster AKS privé en OpenTofu (`*.tf`, `exemple.tfvars.json`, `backend.example.hcl`, tests de plan dans `tests/`) : réseau, NSG et liste blanche, adresses d'entrée et de sortie fixes, zone DNS, identités (nœuds, cert-manager) ; état géré par GitLab, chiffré par OpenTofu |
| `.gitlab-ci.yml`, `ci/` | pipeline GitLab : vérifications, images (kaniko, `ci/kaniko.sh`, registre GitLab et ACR existant), cluster AKS privé (OpenTofu, Entra ID par id_token, arrêt et démarrage planifiés) puis chart Helm par l'API d'Azure (runCommand), ou chart seul sur un cluster existant : [GitLab CI](../../docs/missions-a-distance/exploitation/ci-gitlab.md) |
| `outils/` | `preparer-azure.sh` et `preparer-azure.ps1` (az, glab) : partie manuelle du déploiement AKS hors OpenTofu et Helm, relançable : [partie manuelle](../../docs/missions-a-distance/exploitation/ci-gitlab.md#partie-manuelle-en-deux-commandes-outilspreparer-azuresh-ps1) |
| `hub.example.json` | configuration du hub (backend `kubernetes`) ; le chart génère la sienne |
| `docs/` | sources et rendus des schémas (C4, séquences, déploiement), décrits dans [Architecture](../../docs/missions-a-distance/architecture/README.md) |

## Documentation

Toute la documentation est dans [`docs/missions-a-distance/`](../../docs/missions-a-distance/README.md) :

- [Guide de l'utilisateur](../../docs/missions-a-distance/utilisation/README.md), écran par écran
- [Architecture](../../docs/missions-a-distance/architecture/README.md) : modèle C4, interactions, sécurité de la session
- Exploitation : [fonctionnement](../../docs/missions-a-distance/exploitation/fonctionnement.md),
  [dev local](../../docs/missions-a-distance/exploitation/dev-local.md),
  [couches et images](../../docs/missions-a-distance/exploitation/couches-et-images.md),
  [modèles](../../docs/missions-a-distance/exploitation/modeles-llm.md),
  [AKS privé](../../docs/missions-a-distance/exploitation/aks.md),
  [chart Helm](../../docs/missions-a-distance/exploitation/kubernetes.md),
  [GitLab CI](../../docs/missions-a-distance/exploitation/ci-gitlab.md),
  [sécurité](../../docs/missions-a-distance/exploitation/securite.md),
  [limites connues](../../docs/missions-a-distance/README.md#limites-connues)
