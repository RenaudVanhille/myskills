# Installer myskills

Pour toute personne qui installe les skills et les agents sur son poste. Les
outils à installer selon l'usage sont dans [Prérequis](prerequis.md).

## Par le plugin de l'outil

| Outil | Commande |
| --- | --- |
| GitHub Copilot CLI | `copilot plugin marketplace add RenaudVanhille/myskills` puis `copilot plugin install myskills@myskills` |
| Claude Code | `/plugin marketplace add RenaudVanhille/myskills` puis `/plugin install myskills@myskills` |
| Kiro | Panneau Powers > Add Custom Power > Import power from GitHub > `https://github.com/RenaudVanhille/myskills` (skills uniquement) |
| OpenCode | Pas d'installation native : `uv run scripts/install.py --tools opencode [--global]` |
| Agents Kiro | Les powers ne transportent pas d'agents : `uv run scripts/install.py --tools kiro [--global]` |
| Hermes | Skills : `hermes skills tap add RenaudVanhille/myskills` puis `hermes skills install RenaudVanhille/myskills/skills/<skill>`. Tout, agents compris : `uv run scripts/install.py --tools hermes [--global]` |

Hermes n'a pas d'agents personnalisés : `install.py` y installe
tous les agents sous forme de skills. Hermes ne lit que `~/.hermes/skills` : en projet, `install.py`
affiche la commande `hermes config set skills.external_dirs "<dossier>"` à
lancer une fois (elle remplace les `external_dirs` déjà configurés).

## Synchronisation depuis GitHub (les cinq outils)

`install.py sync` installe et met à jour skills et agents pour les cinq
outils d'un coup. Installation **globale** par défaut, conseillée : les
skills ne dépendent d'aucun projet. Le dépôt étant privé, il faut l'une des
quatre voies ci-dessous pour la première fois ; ensuite,
`uv run ~/.myskills/install.py sync` met à jour vers la dernière release
publiée, pas la tête de `main` (rien n'est réécrit si la version n'a pas changé) et `uv run ~/.myskills/install.py status` dit ce
qui est installé et si GitHub a plus récent.

**1. Archive ZIP, sans jeton ni outil.** Sur la page du dépôt, connecté à
GitHub : Code > Download ZIP. Décompressez-la, puis :

```bash
uv run myskills-main/scripts/install.py sync --source myskills-main --tools claude,copilot
```

Pour mettre à jour, téléchargez un nouveau ZIP et passez-le tel quel :
`uv run ~/.myskills/install.py sync --source ~/Downloads/myskills-main.zip`.

**2. Jeton GitHub, sans gh.** Créez un jeton *fine-grained* (GitHub >
Settings > Developer settings > Personal access tokens), limité au dépôt
`myskills` avec la permission *Contents : Read-only*. Téléchargez le script
avec ce jeton :

```powershell
# PowerShell
$env:MYSKILLS_TOKEN = "github_pat_..."
Invoke-WebRequest https://api.github.com/repos/RenaudVanhille/myskills/contents/scripts/install.py `
  -Headers @{Authorization = "Bearer $env:MYSKILLS_TOKEN"; Accept = "application/vnd.github.raw"} -OutFile install.py
uv run install.py sync --tools claude,copilot
```

```bash
# bash, zsh
export MYSKILLS_TOKEN=github_pat_...
curl -fsSL -H "Authorization: Bearer $MYSKILLS_TOKEN" -H "Accept: application/vnd.github.raw" \
  -o install.py https://api.github.com/repos/RenaudVanhille/myskills/contents/scripts/install.py
uv run install.py sync --tools claude,copilot
```

Le script lit `MYSKILLS_TOKEN` (ou `GH_TOKEN`, `GITHUB_TOKEN`) ; sans
variable ni gh, il demande le jeton dans le terminal, saisie masquée, sans
l'enregistrer. Pour le garder : `setx MYSKILLS_TOKEN github_pat_...` sous
Windows, une ligne `export` dans le profil du shell ailleurs.

**3. Clone git.** Git pour Windows ouvre le navigateur pour se connecter à
GitHub au premier clone (Git Credential Manager) :

```bash
git clone https://github.com/RenaudVanhille/myskills
uv run myskills/scripts/install.py sync --source myskills --tools claude,copilot
```

Pour mettre à jour : `git -C myskills pull`, puis `uv run ~/.myskills/install.py sync`
(la synchro reprend le dossier source de la précédente).

**4. GitHub CLI.** Avec `gh auth login` fait, aucun jeton à gérer :

```bash
gh api repos/RenaudVanhille/myskills/contents/scripts/install.py -H "Accept: application/vnd.github.raw" > install.py
uv run install.py sync --tools claude,copilot
```

En PowerShell, remplacez `> install.py` par `| Set-Content -Encoding utf8 install.py`.

| Option | Effet |
| --- | --- |
| `--global` (défaut) ou `--project DIR` | Dossier personnel, ou projet (version figée pour un client, prioritaire sur la globale) |
| `--tools claude,copilot,opencode,kiro,hermes` | Outils ciblés ; par défaut ceux de la synchro précédente, sinon ceux détectés |
| `--ref REF`, `--repo OWNER/NOM` | Version à installer (défaut : `latest`, la dernière release publiée ; `--ref main` pour la pointe, gardé ensuite) |
| `--source DIR` ou `--source FICHIER.zip` | Copie locale du dépôt (dossier, clone, ZIP de GitHub), sans téléchargement |
| `--models FICHIER` | Modèles de l'abonnement ([Modèles et coûts](../utiliser/modeles-et-couts.md)), gardés pour les synchros suivantes |
| `--force`, `--dry-run` | Réinstaller même sans changement ; tout calculer sans rien écrire |

Dossiers : Claude Code `~/.claude/skills` et `~/.claude/agents` ; Copilot
`~/.copilot/skills` et `~/.copilot/agents` (en projet `.github/agents`, les
skills étant lus dans `.claude/skills` si Claude est ciblé) ; OpenCode
`~/.config/opencode` ; Kiro `~/.kiro` ; Hermes `~/.hermes/skills`. L'état
(version, outils, fichiers installés) est dans `~/.myskills/state.json` ou
`<projet>/.myskills.json` : une synchro retire ce qu'elle avait installé et
qui n'existe plus, et rien d'autre. Choisissez le plugin **ou** `sync` pour
Claude Code et Copilot, pas les deux : les skills apparaîtraient en double.

Les scripts sont en Python 3.10+ et fonctionnent sous Windows, macOS et
Linux. Lancez-les avec [uv](https://docs.astral.sh/uv/) (`uv run scripts/...`) :
uv installe les dépendances déclarées en tête de chaque script (MarkItDown,
Playwright, Pandoc...). Ceux qui n'en ont pas tournent aussi avec `python`.

