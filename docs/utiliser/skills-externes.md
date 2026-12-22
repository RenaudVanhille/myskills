# Skills et agents externes

Installés à part et appelés par leur seul contrat d'interface
(`shared/external/<nom>.contract.json`) ; myskills n'en copie pas le code.

| Skill ou agent | Utilisé par | Installation |
| --- | --- | --- |
| agent `concepteur-deck` (powerpoint-skill, Reno), qui rend avec le skill `markdown-to-pptx` | `document-publisher` : `pptx_publish.py` (`markdown-publish`) prépare la demande (mode `convertir` ou `concevoir`), le lui passe, puis `--check` vérifie le `.pptx` et l'état de relecture | `install.sh` / `install.ps1` du projet powerpoint-skill (sans `--no-agents`), ou fichier de l'agent dans `CONCEPTEUR_DECK_AGENT` ; `check-prerequisites` (groupe `publication`) le cherche |
| `graphify` (Graphify Labs, Apache-2.0) | `architecture-review` (`arch_review.py`) : graphe du code, `--code-only` par défaut (analyse locale) ; documents lus, sur demande, par le modèle du harness ou Ollama | `uv tool install graphifyy`, ou chemin de la commande dans `GRAPHIFY_BIN` ; `check-prerequisites` (groupe `revue`) le cherche |
