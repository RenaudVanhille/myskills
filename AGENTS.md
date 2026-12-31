# Règles des skills et des agents

Ce fichier s'applique à tout skill et à tout agent de ce dépôt, présent ou à
venir (lu par Copilot, OpenCode, Kiro, Hermes et, via `CLAUDE.md`, Claude
Code). **(vérifiée)** : contrôlée par le cas `regles` de
`uv run tests/run.py` ; le reste est relu en revue. Le pourquoi de ces règles
et des exemples : [`docs/contribuer/regles.md`](docs/contribuer/regles.md).

## 1. Portabilité

- Un skill est un dossier `skills/<nom>/` au format
  [Agent Skills](https://agentskills.io) : `SKILL.md` avec `name` égal au nom
  du dossier et une `description` de 1024 caractères au plus **(vérifiée)**.
  `SKILL.md` sous 500 lignes et 16 000 caractères, un agent source sous
  16 000 caractères **(vérifiée)** ; le détail va dans `references/`.
- Il fonctionne dans Copilot, Claude Code, OpenCode, Kiro et Hermes : rien de
  propre à un seul outil dans un `SKILL.md`.
- Un skill ou un agent tiers ne se copie pas : il s'appelle par son contrat
  `shared/external/<nom>.contract.json` (`external-skill.schema.json`,
  `external-agent.schema.json`), cité par un passage de main de type
  `externe` **(vérifiée)**. Le script appelant le trouve, valide la demande
  (schéma `request`) et le livrable (`output_schema`) contre le contrat, et donne la consigne d'installation s'il
  manque.
- Un skill n'appelle un script d'un autre skill de myskills que par
  `scripts/lib/skill_paths.py` (`find_script`, `load_module`, `schema_of`),
  déclaré dans `requires` de son contrat (skill, script, raison, facultatif
  ou non) **(vérifiée : pas de chemin vers un autre skill, chaque appel
  déclaré, cible existante)**. Sans le skill requis, le rapport le signale.
  Un schéma d'entrée partagé se reprend par `input.same_as`.
- Un agent s'écrit une fois dans `src/agents/<nom>.md` ; `scripts/build.py`
  génère les versions Claude Code et Copilot, `scripts/install.py` celles
  d'OpenCode, Kiro et Hermes. On ne modifie jamais un fichier généré.

## 2. Contrats et validation

- **Contrat** : chaque skill a un `contract.json`, chaque agent un
  `src/agents/<nom>.contract.json` **(vérifiée)**. Ils font foi ; la section
  « Contrat » des `SKILL.md`, `docs/reference/` et `catalog.json` en sont générés
  par `uv run scripts/build.py` **(vérifiée : fichiers à jour)**.
- **Scripts déclarés** : tout script de `scripts/` figure dans le contrat,
  avec usage, options et codes de sortie (0 succès, 1 erreur) **(vérifiée)**.
  Une option citée dans un agent, un `SKILL.md`, une référence ou un
  workflow existe dans le script **(vérifiée)**.
- **Entrée** : un script qui lit une description JSON déclare son JSON Schema
  dans `input` et la valide avant tout travail avec `scripts/lib/spec_schema.py`
  (copie faite par `build.py`) **(vérifiée : `input` et `--schema`
  déclarés)**. Toutes les erreurs d'un coup, chacune avec son chemin
  (`items/2/type`), la valeur reçue et les valeurs possibles ou proches
  (« lamda » : lambda ?). `--schema` affiche le
  schéma sur une ligne. Une entrée CSV se contrôle de même (colonnes, ligne
  fautive). Entrée invalide : code 1, rapport avec `errors`, aucun fichier
  produit à moitié.
- **Sortie** : le livrable est vérifié par un script avant d'être rendu
  (`check_drawio.py`, `validate.py`, export et relecture de l'image...) ; un
  livrable non vérifié est signalé comme tel dans le rapport final.
- **Rapport** : un script écrit un rapport JSON court sur la sortie standard,
  dont le JSON Schema est dans le contrat **(vérifiée : schéma présent et
  valide)**, avec `errors` et `warnings` toujours présents **(vérifiée)** ;
  plusieurs fichiers : un objet par fichier dans `results`
  (`shared/scripts/script_report.py`). Ces schémas (entrée et rapport) ne
  valent que pour les scripts au service des skills et des agents ;
  l'outillage du dépôt (`install.py`, `check_commit.py`, `check_pr.py`...)
  n'en a pas : il écrit un bilan en texte, lu par une personne, et son
  rapport JSON avec `--json` (`scripts/tool_output.py`).
- **Entre agents** : une demande suit `shared/schemas/handoff.schema.json`,
  un agent termine par le rapport de `agent-report.schema.json`, en JSON sur
  une ligne, validés par `check_message.py` (`agent-handoff`). Un passage de
  main vise un skill ou un agent qui existe **(vérifiée)**. La liste des
  agents de ces schémas est tenue par `build.py`.
- **Vault Obsidian** : toute note suit l'ontologie `vault-ontology.json`
  (types, propriétés, relations en wikilinks, tags `type/<type>` et
  facettes). Elle et `vault_ontology.py` n'existent qu'une fois, dans
  `skills/markdown-to-obsidian/scripts/lib/` ; un autre skill les charge par
  `require_module("markdown-to-obsidian", "lib/vault_ontology.py")` déclaré
  dans `requires`, jamais par une copie **(vérifiée)**. De même pour les
  autres sources uniques de `SINGLE_SOURCES` (`scripts/contracts_lib.py`) :
  `workspace.py` et ses schémas (`mission-workspace`), `model_store.py` et
  `model-sources.json` (`check-prerequisites`), `providers.json`
  (`cloud-architecture`, par `require_file`). Le skill déclare `vault` dans
  son contrat (`writes`, `reads`) ; les types existent et le script vérifie
  ses notes avec `vault_ontology` avant d'écrire **(vérifiée)**. Dans une
  mission (un répertoire avec `mission.json`), un script qui écrit dans le vault prend celui de la mission et
  refuse tout autre, par `scripts/lib/workspace.py` (`vault_target`)
  **(vérifiée)**. Un nouveau type ou une nouvelle relation s'ajoute dans
  l'ontologie, sans code. Toute écriture passe par `Notes.write` (ou
  `vault_sync`), sous `vault_lock`, en écriture atomique (`save`).
- **Lisibilité dans Obsidian** : une note générée se lit sans ouvrir ses
  liens : titre `#` parlant (repris en alias), liens libellés par le titre
  de la note visée, `callout` pour ce qui demande une action, nombres et
  accords en français (`number`, `count`, `label`), livrable lié
  (`Notes.attach`) et non cité en code. `vault_ontology` tient la section
  « Revues et analyses » des notes visées par une relation `hub`,
  `Tableaux.base` (champ `views`) et `Carte.canvas` (champ `canvas`). La
  section « Mes notes » appartient à l'utilisateur : gardée à chaque
  réécriture, ses callouts `[!question]` et `[!retour]` relus par
  `vault_annotations`. `vault_check.py` signale les écarts (`lisibilité :`).
- **Workflows** : une définition JSON (`skills/decision-log/workflows/`) est
  la seule source des étapes, skills, livrables, contrôles, consignes et
  mémoire du vault ; l'agent `architecture-workflow` la suit sans
  modification. Chaque étape livrée a un `level` et ses skills figurent dans
  ceux de l'agent **(vérifiée)**. Une étape qui ne dépend pas de la
  précédente le dit dans `after`, qui ne cite que des étapes placées avant
  **(vérifiée)**. Une étape dépend de celles dont elle lit un livrable
  (`inputs`), et une étape déclare tout fichier de `donnees/` qu'une autre lit
  **(vérifiée)**. Chaque étape livrée a une `phase` (lecture, cadrage,
  solutioning, chiffrage, restitution) ; les étapes se listent zone par
  zone, dans cet ordre, et aucune ne dépend d'une zone placée après
  **(vérifiée)**. Chaque workflow a au moins un cas dans
  `tests/agent-cases.json` **(vérifiée)** ; les mots d'une demande qui le
  désignent sans figurer dans ses libellés vont dans `keywords`, et toute
  demande mal routée s'ajoute au cas `routage-reference`.

## 3. Sobriété en tokens

- Le script fait le travail mécanique (mise en page, styles, nettoyage,
  rendu, validation) ; le modèle n'écrit qu'une description courte (JSON,
  CSV) et ne décide que ce qui demande du jugement. Jamais de XML draw.io,
  Excalidraw ou de mise en page écrits à la main par le modèle.
- Le modèle ne relit pas un fichier qu'il vient de produire : il lit le
  rapport. Il ne charge `references/` que si le `SKILL.md` le dit.
- Rapports et messages courts : compteurs et erreurs, pas de contenu
  recopié, pas de résumé de ce qui vient d'être fait.
- Une seule question à l'utilisateur, et seulement si la réponse change le
  résultat ; sinon, choisir et dire pourquoi.
- Un changement qui peut changer le coût se mesure avec `tests/cost.py`
  avant et après, en médiane (`--repeat 3`).
- Les descriptions de tous les skills, chargées dans chaque session,
  tiennent ensemble en 24 000 caractères **(vérifiée)** ; une description
  sous 800 caractères **(vérifiée)**, sans recouvrir celle d'un autre skill.
- Moins de tours plutôt qu'une consigne plus courte : un script qui enchaîne
  construction, contrôle et export (`--export`). Un travail indépendant va à
  un sous-agent lancé en parallèle, avec un contexte court.

## 4. Agents

- Les agents orchestrent et valident ; la logique métier vit dans les
  skills. Avant de créer un skill ou un agent, réutiliser ou étendre un
  existant (`catalog.json`, fiches de `docs/reference/`).
- Outils au strict nécessaire, aucun accès web **(vérifiée)**, sauf un agent
  de recherche (`access: web` dans son contrat, aujourd'hui
  `product-scout`) : le web est alors son seul outil, sans fichiers,
  commandes ni skills **(vérifiée)**. Son appelant ne lui donne qu'une fiche
  produite et contrôlée par un script de son contrat (champ `brief` du
  rapport) **(vérifiée)**, relue par l'utilisateur ; sa réponse est contrôlée
  et neutralisée par le même script. Commandes
  shell autorisées : champ `commands` de l'agent source, plus la lecture
  commune (`READ_ALLOW`, `READ_DENY` de `scripts/agents_lib.py`).
- **Niveaux** : chaque skill, agent et étape de workflow déclare son `level`
  (`simple`, `moyen`, `complexe`) **(vérifiée)**. `shared/models.json`
  donne un modèle par niveau et par outil (`null` : modèle de la session) ;
  `build.py` en tire le `model` des agents et leur section sur les niveaux
  (marqueur `{{niveaux}}` dans chaque agent source, **vérifiée**). Le
  mécanique au niveau simple, le jugement au complexe. Chaque agent classe
  ses actions avec une grille et adapte son effort ; un sous-agent seulement
  pour un lot ou une étape d'un autre niveau, avec son modèle.
- Fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais
  dans le dossier temporaire du système (hors du dossier, chaque écriture
  demande une approbation) ; `journal.py submit` le vide. Un
  script garde `tempfile` pour ce qu'il crée et supprime lui-même.
- Une demande qui tient en un skill se lance sans workflow : l'agent qui le
  mène seul le cite dans `alone` de son contrat, un seul agent par skill,
  qui le porte **(vérifiée)**.
- Import et export dans des agents séparés : `document-extractor` importe,
  `document-publisher` exporte **(vérifiée)**. Un moteur de workflow peut
  lancer une conversion par script ; la vision ou la relecture d'un import
  passe à `document-extractor`.

## 5. Local et sûr

- Tout rendu et toute conversion en local. Aucun contenu vers un service
  tiers (SaaS, API de rendu ou de conversion) ; seuls des outils ou
  bibliothèques se téléchargent. Les modèles du harness ne sont pas des
  tiers ; un modèle local (Ollama) est permis ; tout autre fournisseur de
  modèle est un tiers.
- **Non négociable** : aucun document, même en partie, ne part ailleurs que
  vers les modèles du harness. Une recherche web atteint un moteur tiers :
  seuls des mots généraux du marché y vont, jamais un titre d'exigence, un
  extrait ou un nom du client. Un modèle local ne vient que d'une source de
  `shared/model-sources.json` (hôte autorisé, révision épinglée, SHA-256,
  entrée ajoutée par `scripts/pin_model.py`), par `model_store.py`
  (`check-prerequisites`). Un script qui lit un document avec une
  bibliothèque de modèle ou de conversion (faster-whisper, MarkItDown,
  Docling) appelle d'abord `model_store.guard_network()` : seuls les hôtes
  identifiés (`model-sources.json`, `MYSKILLS_ALLOWED_HOSTS`), le proxy et la
  machine restent joignables, tout autre flux est refusé et signalé dans le
  rapport **(vérifiée)**.
  Jamais de bibliothèque qui tire ses modèles d'ailleurs (ModelScope,
  RapidOCR, EasyOCR...) ni d'extra MarkItDown qui envoie le contenu à un
  service (`all`, `audio-transcription`, `az-doc-intel`) **(vérifiée)**.
- Aucun téléchargement de modèle pendant un run : il s'installe avant par
  `doctor.py GROUPE --prefetch` (ou `--models-from`). Un script le lit dans
  le cache vérifié (`model_store.require`, Docling épinglé avec
  `--artifacts-path`, `HF_HUB_OFFLINE`) ; s'il manque, il s'arrête ou se
  replie en donnant cette commande **(vérifiée)**.
- Rendus de navigateur avec Playwright, jamais Puppeteer **(vérifiée)**, sans
  serveur MCP Playwright.
- Un agent ne publie rien en ligne : il produit des fichiers.

## 6. Scripts

- Python 3.10+, lancé par `uv run` (ou `python`), sous Windows, macOS et
  Linux : `pathlib`, `encoding="utf-8"` partout, pas de commande shell propre
  à un système.
- En-tête [PEP 723](https://peps.python.org/pep-0723/) (`# /// script`) avec
  `requires-python` et les dépendances **(vérifiée)**. Bibliothèque standard
  de préférence ; toute dépendance figure dans `shared/dependencies.json`
  avec sa licence et sa raison, et porte un plafond de version majeure
  (`<2`) **(vérifiée)**.
- Un outil externe manquant est signalé avec sa commande d'installation ;
  `check-prerequisites` en tient la liste.

## 7. Noms, livrables et documentation

- Noms en minuscules avec tirets **(vérifiée)**. Textes destinés à
  l'utilisateur en français.
- Schémas pour Confluence : le `.drawio` et le `.drawio.png`. Charte
  graphique commune : `shared/references/style.md`.
- Un apport tiers cite sa source et respecte sa licence ; le dépôt est sous
  licence MIT.
- Documentation : ce qui sert aux humains va dans `README.md` (accueil
  court), `CONTRIBUTING.md` et `docs/` ; ce qui sert aux agents dans
  `SKILL.md`, `references/` et ce fichier. Un fait à un seul endroit, les
  autres pages y renvoient. Liens relatifs valides, `README.md` sous 100
  lignes et chaque page écrite à la main de `docs/` sous 200 lignes
  **(vérifiée)**.

## 8. Avant de livrer un skill ou un agent

1. Un nouveau skill part de `uv run scripts/new_skill.py NOM --level ...
   --description ... --demande ...` (contrat, script, cas, déclenchement et
   ligne de doc déjà conformes). Contrat écrit ou mis à jour : `level`
   (le modèle n'écrit ni ne décide rien : simple ; une description ou une correction : moyen ; concevoir,
   noter, analyser : complexe), `requires` pour chaque script d'un autre
   skill ; pour un agent, le marqueur `{{niveaux}}` ; pour un workflow, un
   `level` par étape. Puis `uv run scripts/build.py`.
2. Au moins un cas dans `tests/cases.json` par script **(vérifiée)**, dont un
   cas d'entrée invalide pour un script qui lit une description ; fixtures
   dans `tests/fixtures/`.
3. `uv run tests/run.py` sans échec, `regles`, `contrats` et `cas-agent`
   compris.
4. Pour un agent, un cas dans `tests/agent-cases.json` avec des contrôles
   sans modèle (`checks`) **(vérifiée)** ; mesure du coût si le
   comportement change.
5. Doc à jour : une ligne dans `docs/utiliser/agents-et-skills.md` pour un
   nouveau skill ou agent **(vérifiée)**, et la page de `docs/` qui parle de
   ce qui change.

## 9. Commits, PR et versions

- Titre de PR en [Conventional Commits](https://www.conventionalcommits.org/fr/) :
  `type(portée): description`, en français, sans point final, 100
  caractères au plus ; portée facultative (le skill ou l'agent touché).
  Vérifié par `uv run scripts/check_commit.py "TITRE"`, à lancer avant
  d'ouvrir ou de renommer une PR.
- Types : `feat` (version mineure), `fix`, `perf` (correctif), `docs`,
  `refactor`, `test`, `ci`, `build`, `chore`, `style`, `revert`. Rupture
  d'un contrat, d'un schéma ou d'une option : `!` après le type ou pied
  `BREAKING CHANGE: ...` (version majeure). Pour forcer une version :
  `release-as` dans `release-please-config.json`, retiré après la release.
- Avant d'ouvrir une PR : `uv run scripts/check_pr.py --base origin/main
  --title "TITRE"` (aussi lancé en CI) ; il refuse une rupture de contrat
  sans `!` et signale zones sensibles, dépendances et coût en jetons.
- Workflows de CI : actions et images épinglées par empreinte, pas de
  `pull_request_target`, aucun secret ni runner privé sur une PR
  **(vérifiée)**.
- Une PR = un sujet = une ligne de `CHANGELOG.md` ; le détail va dans la
  description de la PR. Fusion en **squash** uniquement.
- Ne jamais modifier à la main `CHANGELOG.md`, la version de `plugin.json`,
  de `.claude-plugin/*.json` ni `.release-please-manifest.json`
  **(vérifiée : versions égales, pas de section « Non publié »)** :
  release-please s'en charge.
