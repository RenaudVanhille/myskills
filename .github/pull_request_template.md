<!-- Titre : Conventional Commits en français, ex. « feat(cloud-cost): grille GCP »
     (vérifié par `uv run scripts/check_commit.py "TITRE"`). Une PR = un sujet. -->

## Ce que change la PR

<!-- Une ou deux phrases : le besoin, ce qui est ajouté ou corrigé. Lien vers l'issue de proposition. -->

## Type

- [ ] Nouveau skill
- [ ] Nouvel agent ou workflow
- [ ] Évolution ou correction d'un skill existant
- [ ] Documentation
- [ ] CI, règles, banc de test ou déploiement (revue renforcée)

## Vérifié avant d'ouvrir

- [ ] Contrat (`contract.json` ou `src/agents/<nom>.contract.json`) écrit ou mis à jour, avec son `level`
- [ ] `uv run scripts/build.py` lancé, aucun fichier généré modifié à la main
- [ ] `uv run tests/run.py` sans échec
- [ ] Un cas par script dans `tests/cases.json`, dont un cas d'entrée invalide
- [ ] Rupture d'un contrat, d'un schéma ou d'une option : `!` dans le titre
- [ ] Aucune nouvelle dépendance, ou dépendance justifiée ci-dessous
- [ ] Aucun document ni extrait envoyé ailleurs qu'aux modèles du harness, aucun téléchargement pendant un run
- [ ] Apport tiers : source, version épinglée et licence citées

## Coût en jetons

<!-- Agent, workflow ou SKILL.md existant modifié : mesure avant / après
     (`uv run tests/cost.py --repeat 3`), faite par le mainteneur si vous n'avez pas d'accès à un modèle. -->
