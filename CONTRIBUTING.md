# Contribuer à myskills

Ce guide dit comment proposer un changement. Les règles qui font foi sont dans
[`AGENTS.md`](AGENTS.md) : celles marquées **(vérifiée)** sont contrôlées par
`uv run tests/run.py`, les autres sont relues en revue.

## Préparer son poste

- Python 3.10+ et [uv](https://docs.astral.sh/uv/) (Windows, macOS ou Linux).
- Les outils externes de chaque usage (draw.io, LibreOffice, Tesseract...) :
  `uv run skills/check-prerequisites/scripts/doctor.py tout` dit ce qui manque
  et comment l'installer.
- Pour les missions à distance (`deploy/remote-mission/`) : Docker ou Podman,
  voir « Dev local » dans [son README](deploy/remote-mission/README.md).

## Le cycle d'une contribution

1. **Une branche, un sujet.** Une PR = un sujet = une ligne du `CHANGELOG.md`.
2. **Réutiliser avant de créer.** Regarder [la référence](docs/reference/README.md) : étendre
   un skill ou un agent existant vaut mieux qu'en ajouter un.
3. **Partir du gabarit** pour un nouveau skill :
   `uv run scripts/new_skill.py mon-skill --level simple --description "..." --demande "..."`
   crée le `SKILL.md`, le contrat, un script qui valide déjà son entrée, ses
   cas de test, sa demande de déclenchement et sa ligne de doc ; tout passe
   les règles dès le départ.
4. **Écrire le contrat d'abord** (`contract.json` du skill,
   `src/agents/<nom>.contract.json` de l'agent) : niveau, scripts, options,
   schémas d'entrée et de rapport. Les sections « Contrat », les fiches de `docs/reference/` et
   `catalog.json` en sont générées.
5. **Générer** : `uv run scripts/build.py`. On ne modifie jamais un fichier
   généré (agents Claude Code et Copilot, `layers/lecture.json`, pages de
   `docs/workflows/`...).
6. **Tester** : un cas par script dans `tests/cases.json` (dont un cas
   d'entrée invalide pour un script qui lit une description), fixtures dans
   `tests/fixtures/`, puis `uv run tests/run.py` sans échec. Pour un agent, un
   cas dans `tests/agent-cases.json` et, si le comportement change, une mesure
   du coût avec `uv run tests/cost.py --repeat 3` avant et après.
7. **Documenter** : la doc pour les humains va dans [`docs/`](docs/README.md),
   la consigne pour les agents dans `SKILL.md` et `references/` ; un fait à
   un seul endroit, les autres pages y renvoient. Un nouveau skill ou agent
   prend sa ligne dans [Agents et skills](docs/utiliser/agents-et-skills.md)
   (`tests/run.py` le vérifie). Textes en français.
8. **Contrôler la PR face à main** :
   `uv run scripts/check_pr.py --base origin/main --title "TITRE"`. Il refuse
   une rupture de contrat non déclarée par `!` et signale ce que le
   relecteur regardera (zones sensibles, dépendances, sécurité, coût en
   jetons) : [Ce que vérifie la CI](docs/contribuer/ce-que-verifie-la-ci.md).
9. **Ouvrir la PR** depuis votre fork, avec un titre
   [Conventional Commits](https://www.conventionalcommits.org/fr/)
   (`feat(cloud-cost): grille GCP`, `fix: ...`) et le modèle de description
   rempli. Fusion en squash seulement. Ne jamais toucher à la main
   `CHANGELOG.md` ni aux versions : release-please s'en charge. Sur une PR
   venue d'un fork, la CI ne part pas d'elle-même : le mainteneur la lance
   après relecture. Lancez donc les étapes 6 et 8 vous-même avant.

Où est quoi, fichiers générés et commandes de vérification :
[Le dépôt](docs/contribuer/depot.md).

## Que voulez-vous ajouter ?

| Ajout | Où | Guide |
| --- | --- | --- |
| Un skill | `skills/<nom>/` : `SKILL.md`, `contract.json` (niveau, scripts et leurs schémas, `requires` pour appeler un autre skill), `scripts/` | AGENTS.md §1-3, §6, §8 |
| Un agent | `src/agents/<nom>.md` (avec le marqueur `{{niveaux}}`) et `<nom>.contract.json` ; les schémas des messages entre agents se mettent à jour seuls | AGENTS.md §4 |
| Un workflow | `skills/decision-log/workflows/<nom>.json` (étapes avec niveau, skills, livrables, contrôles, consignes) ; le moteur la suit sans modification et `build.py` en tire sa page dans `docs/workflows/` | AGENTS.md §2, « Workflows » |
| Un type de note du vault | une entrée dans `skills/markdown-to-obsidian/scripts/lib/vault-ontology.json` ; le skill qui l'écrit le déclare dans `vault.writes` de son contrat | AGENTS.md §2, « Vault Obsidian » |
| Un type de session du hub (méthode, comme BMAD) | `deploy/remote-mission/layers/<id>/` | [Ajouter un type de session](docs/contribuer/ajouter-une-couche.md) |

Une faille de sécurité ne s'ouvre pas en issue publique : voir
[SECURITY.md](SECURITY.md).

## Ce qui ne se négocie pas

- **Rien ne sort** : aucun document, même en partie, ne part ailleurs que vers
  les modèles du harness. Rendus et conversions en local, pas de SaaS
  (AGENTS.md §5).
- **Aucun téléchargement pendant un run** : modèles et paquets se préparent
  avant, depuis des sources épinglées.
- **Sobriété en tokens** : le script fait le travail mécanique, le modèle
  n'écrit qu'une description courte et lit un rapport court (AGENTS.md §3).
- **Licences** : un apport tiers cite sa source, sa version épinglée et
  respecte sa licence ; le dépôt est sous licence MIT. Une nouvelle
  dépendance s'ajoute à `shared/dependencies.json` avec sa licence et sa
  raison.
