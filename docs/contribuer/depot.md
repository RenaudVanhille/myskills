# Le dépôt

Pour qui contribue : où est quoi, ce qui est généré et comment on vérifie.
Le parcours d'une contribution est dans [CONTRIBUTING.md](../../CONTRIBUTING.md),
les règles qui font foi dans [AGENTS.md](../../AGENTS.md).

## Où est quoi

| Chemin | Rôle |
| --- | --- |
| `AGENTS.md` | Règles que suit tout skill et tout agent, présent ou à venir (lu par Claude Code via `CLAUDE.md`) |
| `plugin.json` | Manifeste [Agent Plugins 1.0](https://vercel.com/kb/guide/agent-plugins), lu par Copilot et Kiro |
| `.claude-plugin/` | Manifeste et marketplace Claude Code |
| `skills/<nom>/SKILL.md` | Skills au format [Agent Skills](https://agentskills.io) |
| `src/agents/` | **Source** des agents, en format neutre (à modifier ici) |
| `agents/` | Agents Claude Code, générés |
| `com.github.copilot/agents/` | Agents Copilot, générés |
| `skills/markdown-to-obsidian/scripts/lib/vault-ontology.json` | Ontologie du vault Obsidian (types de notes, propriétés, relations typées, tags), source unique : les autres skills la chargent avec `vault_ontology.py` par `skill_paths` (`requires`), sans copie |
| `shared/scripts/workspace.py`, `model_store.py`, `shared/providers.json` | Sources uniques copiées par `build.py` dans un seul skill porteur (`mission-workspace`, `check-prerequisites`, `cloud-architecture`) ; les autres skills les chargent par `skill_paths` (`requires`) |
| `shared/references/style.md` | Charte graphique, copiée dans les skills listés dans `shared/targets.txt` (règles communes et section du format) |
| `shared/schemas/` | JSON Schema des contrats, du message de passage et du rapport final des agents |
| `docs/reference/`, `catalog.json` | Une fiche par agent et par skill, et le catalogue machine, générés depuis les contrats ; `catalog.json` indexe les skills (rôle des scripts, dépendances) et renvoie à leur `contract.json` |
| `scripts/build.py` | Régénère les fichiers générés ; à lancer avant chaque commit (`uv run scripts/build.py`) |
| `scripts/new_skill.py` | Gabarit d'un nouveau skill, conforme aux règles dès le départ |
| `scripts/check_pr.py` | Contrôle d'une PR face à sa base : [Ce que vérifie la CI](ce-que-verifie-la-ci.md) |
| `shared/dependencies.json` | Paquets Python permis dans les en-têtes PEP 723, avec licence et raison |
| `.github/` | CI, `CODEOWNERS` (relecteurs et zones sensibles), modèles de PR et d'issues |
| `scripts/check_commit.py` | Vérifie un titre de PR ou un message de commit (Conventional Commits), lu par release-please |
| `release-please-config.json`, `.release-please-manifest.json` | Release automatisée : sections du journal, fichiers dont la version monte, version publiée |
| `scripts/install.py` | Installation et synchronisation depuis GitHub (`sync`, `status`) pour les cinq outils, en global ou par projet |
| `deploy/remote-mission/` | Missions menées à distance, hors des skills : hub connecté par GitLab (`service/hub_server.py`), une session par utilisateur et par mission (OpenCode web, porte signée, espace persistant, publication au nom de l'utilisateur, sorties par nom de domaine réglées par mission via un relais de sortie) sur AKS privé (OpenTofu) ou un autre Kubernetes (chart Helm), image avec les outils de tous les skills, dev local docker-compose ; contrat et tests dans `run.py` ([guide](../../deploy/remote-mission/README.md)) |
| `tests/` | Documents de test, résultats attendus, `run.py` (scripts), `judge.py` (agents et déclenchement des skills), `cost.py` (coût des agents, historique dans `costs.csv`) `benchmark.py` (modèles comparés par niveau, essais dans `benchmark.csv`) et `bench_writing.py` (leur rédaction) |

| `docs/` | Documentation pour les humains ; `docs/workflows/` est générée |

## Fichiers générés

`uv run scripts/build.py` régénère tout ce qui se tire d'une source : agents
Claude Code et Copilot (depuis `src/agents/`), section « Contrat » des
`SKILL.md`, fiches de [`docs/reference/`](../reference/README.md) et `catalog.json` (depuis les `contract.json`),
pages de [`docs/workflows/`](../workflows/README.md) (depuis
`skills/decision-log/workflows/`), copies des bibliothèques partagées et
manifestes du plugin. On ne modifie jamais un fichier généré : on modifie sa
source, puis on relance `build.py`. Le cas `contrats` de `tests/run.py`
échoue si un fichier généré n'est pas à jour.

## Vérifier

| Commande | Ce qu'elle vérifie |
| --- | --- |
| `uv run tests/run.py` | chaque script sur ses cas (`tests/cases.json`), les règles mécaniques d'`AGENTS.md` (cas `regles`, doc comprise), les contrats et la préparation des cas d'agent |
| `uv run tests/judge.py` | les agents et le déclenchement des skills, avec un modèle |
| `uv run tests/cost.py` | le coût réel des agents : [Mesurer les coûts](mesurer-les-couts.md) |
| `uv run tests/benchmark.py` | le plan du banc d'essai des modèles par niveau : [Comparer les modèles](mesurer-les-couts.md#comparer-les-modèles-par-niveau) |
| `uv run scripts/check_commit.py "TITRE"` | le titre d'une PR (Conventional Commits) |
| `uv run scripts/check_pr.py --base origin/main --title "TITRE"` | ce que la PR change face à main : [Ce que vérifie la CI](ce-que-verifie-la-ci.md) |
| `claude plugin validate .` | le plugin Claude Code |

Les scripts de `scripts/` (outillage du dépôt) écrivent un bilan en texte ;
`--json` donne leur rapport complet sur une ligne, pour un agent ou un test.
