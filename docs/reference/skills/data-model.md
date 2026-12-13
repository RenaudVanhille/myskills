<!-- Fichier généré par scripts/build.py depuis skills/data-model/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `data-model`

[Tous les agents et skills](../README.md)

Modèle de données conceptuel et logique tiré des exigences, du glossaire et des interfaces : entités, champs typés, clés, relations 1-1, 1-n, n-n, données personnelles et de santé repérées. Le script contrôle le modèle et écrit le diagramme entité-relation Mermaid, le dictionnaire de données et le schéma PostgreSQL (clés étrangères, tables d'association). À utiliser pour un modèle de données, un MCD ou MLD, un diagramme entité-relation, un dictionnaire de données ou un DDL de départ.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Les exigences (exigences.json de requirements-catalog), le glossaire, le découpage en domaines s'il existe (domaines.json de domain-design : un modèle par contexte borné) et, s'il existe, api.json d'api-contract (ressources)
- Description JSON du modèle (model_build.py --schema) : entités, champs typés, clés, données personnelles, relations 1-1, 1-n, n-n
- Pour un existant : le schéma SQL de la base actuelle (CREATE TABLE), lu par model_import.py

## Sorties

- &lt;nom&gt;.mmd : diagramme entité-relation Mermaid (erDiagram)
- &lt;nom&gt;.md : diagramme et dictionnaire de données (champs, types, clés, données personnelles, relations)
- &lt;nom&gt;.sql : schéma PostgreSQL (tables, clés primaires et étrangères, tables d'association des relations n-n ; avec le découpage, un schéma par contexte et aucune clé étrangère entre contextes)
- modele.json : brouillon du modèle actuel tiré du schéma SQL (model_import.py), à relire puis construire

## Scripts

### `model_build.py`

Contrôle noms uniques, une clé par entité, références et extrémités de relations, exigences citées ; avec le découpage (domains), contexte de chaque entité connu et conforme au propriétaire du découpage, liens entre contextes signalés avec la relation de la carte qui les porte ; signale entité isolée, relation n-n, données personnelles et de santé ; écrit le diagramme Mermaid, le dictionnaire de données et le DDL PostgreSQL (un schéma par contexte, référence sans clé étrangère entre contextes), puis relit le diagramme.

```text
uv run scripts/model_build.py MODELE.json [--out-dir DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `MODELE.json` | description du modèle de données |
| `--out-dir` | dossier des fichiers produits (défaut : celui de la description) |
| `--schema` | affiche le schéma de la description sur une ligne |

Codes de sortie : 0 diagramme, dictionnaire et DDL écrits, diagramme relu (avertissements possibles : entité isolée, n-n, données personnelles ou de santé, rendu non vérifié) ; 1 description invalide, nom ou champ en double, clé absente ou multiple, entité ou exigence citée absente ; aucun fichier produit.

### `model_import.py`

Écrit le brouillon de modele.json depuis le schéma SQL d'une base existante : une entité par table, un champ par colonne au type simple, une référence par clé étrangère (en ligne ou en contrainte de table), table d'association en relation n-n, données personnelles devinées par le nom des colonnes ; instruction illisible signalée avec sa ligne, clé primaire composée ou absente et clé étrangère vers une table absente signalées ; brouillon validé contre le schéma de model_build.py avant d'être écrit, jamais par-dessus une description existante.

```text
uv run scripts/model_import.py SCHEMA.sql [...] [--out modele.json] [--title TITRE]
```

| Option | Effet |
| --- | --- |
| `SCHEMA.sql` | fichiers SQL (DDL : CREATE TABLE de PostgreSQL, MySQL, SQL Server, Oracle, SQLite) ou dossiers qui en contiennent |
| `--out` | description écrite (défaut : modele.json à côté de la première source) ; refusée si elle existe |
| `--title` | titre du modèle (défaut : « Modèle de données actuel ») |

Codes de sortie : 0 brouillon écrit et conforme au schéma de model_build.py ; 1 source introuvable, aucun CREATE TABLE reconnu, instruction illisible, table en double, description existante ou brouillon non conforme ; rien n'est écrit.

## Liens avec les autres skills et agents

- Utilise [`domain-design`](domain-design.md) (`domain_build.py`, facultatif) : valider le découpage en domaines (domains) contre son schéma.
- Passe la main à [`domain-design`](domain-design.md) : lien entre deux contextes qu'aucune relation de la carte ne porte, ou entité sans contexte propriétaire : revoir le découpage.
- Passe la main à [`data-protection`](data-protection.md) : le modèle contient des données personnelles : registre des traitements et AIPD.
- Passe la main à [`diagram-export`](diagram-export.md) : une image du diagramme est demandée (PNG, SVG) : export du .mmd.
- Passe la main à [`api-contract`](api-contract.md) : les ressources des interfaces doivent suivre le modèle (champs et types).
- Passe la main à `utilisateur` : une cardinalité ou la nature d'une donnée n'est pas tranchée par les exigences : la question à poser.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **modele-donnees** : Modèle de données : diagramme Mermaid relu, dictionnaire, DDL PostgreSQL (clé étrangère générée côté n, ref existant gardé, table d'association n-n), données personnelles et de santé signalées ; entité sans clé, ref et relation vers une entité absente refusées.
- **modele-contextes** : Modèle de données après le découpage en domaines : un schéma PostgreSQL par contexte, aucune clé étrangère entre contextes (identifiant de référence commenté), liens entre contextes signalés avec la relation de la carte qui les porte ou son absence ; contexte inconnu, propriétaire contraire au découpage et entité sans contexte refusés.
- **modele-existant** : Modèle d'une base existante tiré de son DDL : clés en ligne et en contrainte, identifiants entre guillemets, table d'association en n-n, données personnelles devinées, clé étrangère vers une table absente signalée ; brouillon construit ensuite par model_build.py ; description existante et parenthèse non fermée refusées.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/data-model/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/data-model/contract.json)
