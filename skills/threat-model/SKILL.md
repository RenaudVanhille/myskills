---
name: threat-model
description: "Prépare le modèle de menaces STRIDE d'une architecture décrite en JSON (celle des schémas cloud) : frontières de confiance, flux qui les traversent, une menace type par catégorie applicable avec sa mesure et son statut à compléter. À utiliser pour une analyse de sécurité d'une architecture cloud, d'une option d'architecture ou d'une infrastructure existante."
---

# threat-model

Les chemins `scripts/...` sont relatifs au dossier de ce skill. L'entrée est
la description JSON de `cloud_build.py` (skill `cloud-architecture`, qui
doit être installé à côté) : `--schema` l'affiche. Vous ne décidez que ce
qui demande du jugement : garder, préciser et compléter les menaces.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : complexe (modèle puissant).
- **Entrées** : Description JSON de l'architecture, celle de cloud_build.py (skill cloud-architecture) : groupes, services typés, flux avec protocole ; Ou la description cloud d'une option d'architecture-options (schemas/option-<id>.cloud.json).
- **Sorties** : <sujet>.threats.md : frontières de confiance, flux qui les traversent, une menace type par catégorie STRIDE applicable, mesure type ; après threat_review.py, menaces précisées, mesures retenues, statuts et menaces écartées avec leur raison ; <sujet>.threats.json : les mêmes menaces en données, auxquelles le modèle répond par un fichier de décisions.
- **`stride.py`** : Prépare le modèle de menaces STRIDE à partir de la même description : frontières de confiance, flux qui les traversent, une menace type par catégorie applicable, avec mesure type et statut à compléter ; propose comme traité ce que la description prouve déjà (flux chiffré), et donne à chaque menace sa nature, son type, son flux et son chiffrement pour les règles de threat_review.py. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **`threat_review.py`** : Reporte dans le modèle STRIDE les décisions du modèle sur les menaces, données dans un court fichier JSON : règles groupées (catégorie, nature, type, élément, flux traversant ou chiffré) et décisions par menace (statut, mesure retenue, menace précisée, raison), plus les propositions de stride.py ; vérifie chaque décision et règle, réécrit <sujet>.threats.md depuis <sujet>.threats.json, compte les menaces par statut, par règle et celles encore à analyser. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `cloud-architecture` (`cloud_build.py`, obligatoire) : lire la description comme le schéma : types de services, groupes, frontières et numéros de flux F1, F2....
- **Dépend de** `markdown-to-obsidian` (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- **Dépend de** `mission-workspace` (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- **Vault Obsidian** : écrit les notes de type `modele-menaces` ; lit les notes typées, selon l'ontologie du vault (`vault_ontology.py` du skill markdown-to-obsidian).
- **Passe la main** au skill `cloud-architecture` : schéma des menaces (cloud_build.py --view threats), mêmes numéros de flux.
- **Passe la main** au skill `well-architected-review` : contrôler aussi les piliers Well-Architected du fournisseur.
- **Passe la main** à l'utilisateur : compléter avec lui les mesures retenues et les statuts des menaces.

## 1. Préparer le modèle

```bash
uv run scripts/stride.py SUJET.json
uv run ../cloud-architecture/scripts/cloud_build.py SUJET.json --view threats --out SUJET-menaces.drawio
```

Dans un workflow avec un vault Obsidian, ajoutez à `stride.py` `--vault
VAULT --folder DOSSIER [--option ID]` : une note `modele-menaces`
(compteurs, flux à risque) rejoint la mémoire partagée, reliée à l'option.

Les comptes, VPC, sous-réseaux, security groups, clusters, namespaces,
`onprem`, `internet` et `boundary` sont des frontières de confiance
(`"boundary": false` ou `true` pour forcer) ; une entité externe (`user`,
`external`...) est hors frontière. `stride.py` écrit `SUJET.threats.md` :
frontières, flux qui les traversent (en tête, avec chiffrement déclaré ou
non), puis une menace type par catégorie STRIDE applicable à chaque
élément, avec une mesure type et les colonnes « Mesure retenue » et
« Statut » à compléter, et `SUJET.threats.json`, les mêmes menaces en
données. Les numéros F1, F2... sont les mêmes que sur le schéma `threats`.

## 2. Décider, sans réécrire le tableau

Lisez le tableau une fois, puis écrivez seulement vos décisions dans un
court `SUJET.decisions.json` (`threat_review.py --schema`). Les menaces
d'une même sorte se décident d'un coup par une règle (`rules`, la première
qui correspond s'applique) ; `threats` ne sert qu'aux menaces à préciser ou
à traiter autrement, et l'emporte sur les règles.

```json
{"model": "SUJET.threats.json",
 "rules": [{"match": {"stride": "R"}, "status": "traitee", "measure": "CloudTrail et journaux applicatifs centralisés"},
           {"match": {"kind": ["store"], "stride": "TI"}, "status": "traitee", "measure": "Chiffrement KMS, accès privé"},
           {"match": {"kind": ["flow"], "crossing": false}, "status": "ecartee", "why": "flux interne au VPC"}],
 "threats": {"M001": {"status": "traitee", "measure": "WAF et MFA sur le portail", "threat": "Vol de session d'un assuré"}}}
```

Critères de `match`, tous remplis : `stride` (lettres), `kind` (external,
process, store, network, flow), `type` (`aws:rds` ou `rds`), `element`
(texte du nom), `crossing` et `encrypted` (flux), `ids`. `status` :
`traitee` (avec `measure`), `a-traiter`, `acceptee` ou `ecartee` (avec
`why`, celle de l'utilisateur pour une acceptation). Ce que la description
prouve (flux chiffré) est déjà proposé comme traité par `stride.py` et
repris, sauf règle, décision ou `"suggested": false`.
Ensuite :

```bash
uv run scripts/threat_review.py SUJET.decisions.json
```

Il vérifie chaque décision (menace inconnue, mesure ou raison manquante),
réécrit `SUJET.threats.md` (menaces écartées à part) et compte les menaces
encore à analyser. Relancer `stride.py` remet le tableau à blanc :
relancez alors `threat_review.py`, qui signale un identifiant décalé si
vous donnez `element`.

## 3. Relire avec l'utilisateur

Une menace sans mesure retenue reste « à traiter ». Notez dans le journal du
workflow (skill `decision-log`) une menace écartée et pourquoi. Pour
compléter la revue, lancez `well-architected-review` sur la même
description.
