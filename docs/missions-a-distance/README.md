# Missions à distance

Une mission myskills peut se mener à distance : elle vit dans son dépôt GitLab, l'utilisateur se connecte
au hub avec son compte GitLab et travaille avec l'agent dans son navigateur, sans rien installer. Le code
et le déploiement sont dans [`deploy/remote-mission/`](../../deploy/remote-mission/README.md).

## Utilisation

Pour ceux qui mènent ou suivent une mission depuis le hub :
[Guide de l'utilisateur](utilisation/README.md), écran par écran.

## Architecture

Le modèle C4, les interactions clés et la sécurité de la session :
[Architecture](architecture/README.md).

## Exploitation

| Je veux… | Page |
| --- | --- |
| Comprendre le hub, la porte et la session | [Fonctionnement](exploitation/fonctionnement.md) |
| Savoir quand une session s'endort, se met à jour, disparaît | [Durée de vie d'une session](exploitation/duree-de-vie.md) |
| Essayer ou développer sur mon poste | [Dev local](exploitation/dev-local.md) |
| Choisir les méthodes proposées et construire les images | [Couches et images](exploitation/couches-et-images.md) |
| Proposer des missions sans GitLab, supprimées après quelques jours | [Missions éphémères](exploitation/missions-ephemeres.md) |
| Raccorder un fournisseur de modèles | [Modèles : LiteLLM ou Foundry](exploitation/modeles-llm.md) |
| Créer le cluster AKS privé | [Infrastructure AKS](exploitation/aks.md) |
| Installer sur un cluster Kubernetes | [Chart Helm](exploitation/kubernetes.md) |
| Être alerté d'une panne et sauvegarder les espaces | [Supervision et sauvegarde](exploitation/supervision.md) |
| Déployer par le pipeline GitLab | [GitLab CI](exploitation/ci-gitlab.md) |
| Vérifier qu'une mission ne fuit pas | [Sécurité : accès, sorties, recette](exploitation/securite.md) |
| Ajouter une méthode (couche) | [Ajouter une couche](../contribuer/ajouter-une-couche.md) |

## Limites connues

- Déployé une fois sur un AKS privé (connexion, session) ; les tests automatiques se jouent face à des API
  simulées (Azure Resource Manager, API Kubernetes, GitLab), et le dev local de bout en bout sans Docker.
- AKS : un cluster arrêté (pipeline planifié) ne sert rien ; une session ouverte à ce moment reprend au démarrage
  suivant, avec son espace. Le premier nœud ajouté par la mise à l'échelle met quelques minutes à venir.
- Backend `kubernetes` : une session endormie garde ses deux volumes ; le quota `maxVolumes` les borne.
- Un redémarrage du hub garde les connexions, chiffrées ; les sessions continuent.
- Les pièces jointes passent par l'interface d'OpenCode. Le vault se parcourt dans la page des fichiers
  (notes, liens, rétroliens, tableaux) ; les vues Bases autres que celles de myskills, la carte `.canvas`
  et le graphe se lisent dans Obsidian, en local après publication.
- Couche `bmad` : l'image n'a pas encore été construite (pas de démon Docker dans l'environnement de
  développement) ; installation, roues des scripts et projet type vérifiés hors image. Installer ou
  mettre à jour BMAD (`npx`) est refusé dans la session : cela se fait sur le dépôt. Le chart ne
  précharge que l'image de la couche par défaut.
