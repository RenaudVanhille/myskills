# Ce que vérifie la CI

Pour qui ouvre une PR et veut savoir ce qui sera contrôlé, et comment le
lancer avant. Tout se lance aussi en local, sans modèle ni secret.

## Avant d'ouvrir la PR

```bash
uv run scripts/build.py
uv run tests/run.py
uv run scripts/check_pr.py --base origin/main --title "feat(mon-skill): ce que la PR apporte"
```

`tests/run.py` juge le dépôt tel qu'il est : chaque script sur ses cas, les
règles marquées **(vérifiée)** d'[AGENTS.md](../../AGENTS.md), les contrats,
les fichiers générés et la doc. `check_pr.py` juge ce que la PR change par
rapport à sa base, ce que `tests/run.py` ne peut pas voir.

## Les jobs d'une PR

| Job | Ce qu'il fait |
| --- | --- |
| `scripts` | `uv run tests/run.py` ; les cas des missions à distance ne tournent que là où ils ont un sens (champ `platforms` de `tests/cases.json`) |
| `rendus` | les cas lents qui rendent des images (draw.io, Playwright, LibreOffice) |
| `deploiement` | le chart Helm et le module OpenTofu des missions à distance |
| `conventional-commits` | le titre de la PR (`scripts/check_commit.py`) |
| `controle-pr` | `scripts/check_pr.py` face à la base ; son bilan s'affiche dans le résumé du job |

La CI tourne sur les runners du mainteneur, sans aucun secret. Une PR
venue d'un fork n'y lance rien d'elle-même : après relecture, le mainteneur
la teste par « Run workflow » (workflow `tests`, numéro de la PR). Tant que
ce n'est pas fait, aucun job n'apparaît : c'est normal, rien n'est à
corriger. D'où l'intérêt de lancer `tests/run.py` et `check_pr.py` vous-même
avant d'ouvrir la PR.

Un nouveau push annule le lancement précédent de la PR, et la fermer ou la
fusionner annule ce qui restait en file : un job « cancelled » sur un ancien
commit n'est pas un échec.

Le miroir GitLab rejoue les mêmes contrôles (job `verifier:depot` de
`deploy/remote-mission/.gitlab-ci.yml`) avant de construire la moindre image.

## Le bilan de check_pr.py

| Partie | Erreur (la PR échoue) | Avertissement (le relecteur regarde) |
| --- | --- | --- |
| Périmètre | | skills, agents et workflows touchés ; zones sensibles ; cas de test d'un autre skill modifiés ou supprimés (revue renforcée) |
| Contrats | skill, agent, script, option ou champ de rapport retiré, champ d'entrée devenu obligatoire, sans `!` dans le titre | |
| Dépendances | | paquet ajouté à `shared/dependencies.json` (licence, raison) |
| Sécurité | | alerte nouvelle du lint de sécurité (`exec`, `eval`, `pickle`, `shell=True`, archive non filtrée...) sur un script changé |
| Jetons | nouveau skill sans demande dans `tests/triggers.json` | description longue ou proche de celle d'un autre skill, `SKILL.md` qui grossit de plus de 20 %, mesure de coût attendue |

Une rupture de contrat n'est pas interdite : elle se déclare par `!` après le
type (`feat(mon-skill)!: ...`), et release-please publie alors une version
majeure.

## Zones sensibles

Les chemins listés sous « Zones sensibles » de
[`.github/CODEOWNERS`](../../.github/CODEOWNERS) (règles, banc de test, CI,
scripts du dépôt, `shared/`, déploiement, release) passent en revue
renforcée : une PR qui y touche se relit ligne à ligne. Une contribution
habituelle (un skill, un agent, un workflow, une page de doc) n'y touche
pas, sauf la ligne de [Agents et skills](../utiliser/agents-et-skills.md)
et ses cas dans `tests/cases.json`.

## Dépendances

Chaque paquet d'un en-tête PEP 723 figure dans `shared/dependencies.json`,
avec sa licence et la raison de l'ajouter. Préférez la bibliothèque
standard ; un paquet qui télécharge un modèle ou envoie un contenu ailleurs
est refusé ([Les règles expliquées](regles.md#local-et-sûr-5)).
