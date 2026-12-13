# Les règles expliquées

Pour qui contribue et veut comprendre les règles d'[AGENTS.md](../../AGENTS.md).
AGENTS.md ne garde que les règles, parce qu'il est lu par l'agent à chaque
session ouverte sur le dépôt : chaque ligne y coûte des jetons. Le pourquoi
et les exemples sont ici. En cas de doute, AGENTS.md fait foi.

## Pourquoi tant de contrôles

Les skills et les agents servent dans des workflows multi-agents : chaque
étape doit être prévisible, respecter son contrat à la lettre et coûter le
moins de jetons possible. Une règle marquée **(vérifiée)** est contrôlée par
le cas `regles` de `uv run tests/run.py` : elle ne peut pas être oubliée. Une
règle qu'on peut vérifier mécaniquement le devient dès qu'on le peut.

## Portabilité (§1)

Un skill tiers n'est jamais copié dans myskills : sa version, sa licence et
ses mises à jour restent chez son auteur. On l'appelle par son seul contrat
d'interface. Exemple : l'agent `concepteur-deck` (PowerPoint) reçoit une
demande préparée par `pptx_publish.py` et validée contre le schéma `request`
de son contrat ; le livrable est ensuite vérifié contre `output_schema`.

Un skill n'appelle un autre skill que par `skill_paths.py` : l'emplacement
d'installation change d'un outil à l'autre, et la dépendance déclarée dans
`requires` se voit dans les contrats et les fiches de
[`docs/reference/`](../reference/README.md).

## Contrats et messages d'erreur (§2)

Un message d'erreur sert au modèle à corriger seul, du premier coup. Il donne
donc le chemin (`items/2/type`), la valeur reçue et les valeurs possibles ou
proches (« lamda » : lambda ?), et toutes les erreurs d'un coup : un aller
et retour par erreur coûterait un tour chacune.

Les livrables sont vérifiés par un script avant d'être rendus :
`check_drawio.py`, `validate.py`, export puis relecture de l'image. Le
modèle lit le rapport, pas le fichier.

## Vault Obsidian (§2)

L'ontologie et `vault_ontology.py` n'existent qu'une fois : une copie
dériverait, et deux skills écriraient des notes incompatibles. Le verrou du
vault et l'écriture atomique permettent de lancer des étapes en parallèle
sans perdre de note ni de section. `vault_check.py` vérifie un vault et
exporte son graphe typé.

## Sobriété en jetons (§3)

Le coût suit surtout le nombre de tours, pas la longueur des consignes : un
script qui enchaîne construction, contrôle et export en un appel vaut mieux
qu'une consigne raccourcie. Une seule exécution d'un agent varie de ±30 % :
`tests/cost.py --repeat 3` retient la médiane. Voir
[Mesurer les coûts](mesurer-les-couts.md).

## Agents (§4)

Chaque agent classe ses actions avec une grille (simple, moyen, complexe) et
adapte son effort ; il monte d'un niveau si une action échoue. Les fichiers
de travail vont dans `.myskills-tmp/` du dossier de travail parce qu'hors de
ce dossier, chaque écriture demande une approbation à l'utilisateur.

## Local et sûr (§5)

Les modèles du harness (Claude, Copilot, Kiro... sous offre entreprise, avec
sa politique de sécurité et de non-rétention) ne sont pas des tiers : un
script peut leur confier un travail de modèle, de préférence au niveau
simple.

`model_store.guard_network()` laisse joignables les hôtes identifiés
(`model-sources.json`, `MYSKILLS_ALLOWED_HOSTS`), le proxy et la machine ;
tout autre flux est refusé et signalé dans le rapport. Ainsi une
bibliothèque qui tenterait d'envoyer un document ailleurs est arrêtée, sans
couper le réseau utile.

## Versions (§9)

Les versions et `CHANGELOG.md` sont produits par
[release-please](https://github.com/googleapis/release-please) à partir des
titres des commits de `main` ; personne ne les écrit à la main, ce qui
supprime les conflits sur le journal. Le titre de la PR devient, au squash,
le commit que release-please lit : c'est la ligne qu'on lira dans le
journal. release-please tient à jour une PR `chore(main): release X.Y.Z` ;
la fusionner publie le tag `vX.Y.Z` et la release GitHub. Le titre est
contrôlé en CI (workflow `titre-pr`).

Un pied `Release-As:` dans le message d'un squash n'est pas lu : pour forcer
une version, mettez `release-as` dans `release-please-config.json`, puis
retirez-le après la release.
