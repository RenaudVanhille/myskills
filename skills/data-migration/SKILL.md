---
name: data-migration
description: "Prépare la reprise des données d'une application existante vers la nouvelle : correspondance champ à champ, règles de transformation et de transcodage, données écartées, contrôles de rapprochement, répétitions, ordre et durée de chargement, bascule heure par heure et retour arrière. Le script propose la correspondance et refuse un champ oublié. À utiliser pour un plan de reprise de données ou de bascule, pas pour décider du sort des applications (migration-assessment)."
---

# data-migration

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Vous décidez
des règles et de la bascule ; le script rapproche, contrôle et calcule. Ne
relisez pas les fichiers produits : lisez le rapport.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : complexe (modèle puissant).
- **Entrées** : Modèles de données source et cible (modele.json de data-model ; pour une base existante, tiré de son SQL par model_import.py) ; Description JSON du plan (reprise.json), écrite d'abord par migration_build.py --draft : correspondance, règles, données écartées, volumes, répétitions, bascule.
- **Sorties** : <nom>.md : correspondance champ à champ, données non reprises, ordre de chargement, contrôles de rapprochement, répétitions, bascule heure par heure et retour arrière ; <nom>.csv : correspondance, séparateur point-virgule, relue par le script.
- **`migration_build.py`** : Avec --draft, rapproche par les noms les entités et champs des modèles source et cible et liste les restes à traiter ; sinon contrôle le plan : chaque entité et champ source repris ou écarté avec sa raison, champs cible obligatoires alimentés, types compatibles avec la règle, tables de transcodage, dédoublonnage, données personnelles protégées en répétition ; calcule l'ordre et la durée de chargement, la bascule et le dernier moment du retour arrière ; déduit les contrôles de rapprochement ; écrit <nom>.md et <nom>.csv. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `data-model` (`model_build.py`, facultatif : sans lui, avertissement) : valider les modèles source et cible contre leur schéma.
- **Passe la main** au skill `data-model` : le modèle source ou cible manque : model_import.py depuis le SQL de l'existant, model_build.py pour la cible.
- **Passe la main** au skill `data-protection` : des données personnelles sont reprises : durées de conservation et base légale à vérifier avant de les charger.
- **Passe la main** au skill `solution-estimate` : la reprise se chiffre : un lot par système source, les répétitions et la bascule.
- **Passe la main** à l'utilisateur : le sort d'une donnée source ou la fenêtre d'arrêt n'est pas tranché par les documents.

## 1. Obtenir les deux modèles

La source et la cible sont des `modele.json` de `data-model`. Pour une base
existante, `model_import.py` (skill `data-model`) l'écrit depuis son SQL.
Sans SQL, décrivez les fichiers ou tables reçus dans un `modele.json`.

```bash
uv run scripts/migration_build.py reprise.json --draft --source ANC=source/modele.json --target modele.json --title "Portail"
```

Un `--source ID=...` par système source. Le brouillon rapproche par les noms
seulement ; ce qui reste est dans les listes `_a_traiter`.

## 2. Compléter le plan

`uv run scripts/migration_build.py --schema` affiche le schéma. À décider :

- `fields` : une ligne par champ cible. `rule` : `copie`, `conversion`,
  `calcul` et `defaut` (avec `detail`), `transcodage` (table `values`, ou sa
  référence dans `detail`), `genere` (par la cible), `vide`. `if_empty` dit
  quoi faire quand un champ obligatoire est vide dans la source ;
- `ignored` et `not_migrated` : chaque champ, entité ou relation n-n source
  non repris, avec sa raison ; `new_only` : entité cible qui démarre vide ;
- `dedupe` quand plusieurs sources alimentent la même entité ; `links` pour
  chaque relation n-n de la cible ;
- `volume` par entité et `throughput` (lignes par heure). Une valeur non
  mesurée se dit à l'utilisateur comme une hypothèse ;
- `rehearsals` : au moins une à volume réel (`full_volume`) ; des données
  personnelles réelles ou pseudonymisées demandent une `protection` ;
- `cutover` : étapes avec `hours`, `after`, `owner`, au moins un `controle`
  et un `go-no-go` ; `rollback.until` est la dernière étape après laquelle
  on peut encore revenir. Facultatif seulement au fil de l'eau.

Ne devinez pas le sens d'un code source ni le sort d'une donnée : posez la
question, une seule fois, avec la liste des cas.

## 3. Construire

```bash
uv run scripts/migration_build.py reprise.json
```

Le script écrit `reprise.md` (correspondance, ordre de chargement, contrôles
de rapprochement, répétitions, bascule) et `reprise.csv`. Code 1 : corrigez
chaque erreur citée, puis relancez. Un avertissement sur la fenêtre ou la
durée de chargement se présente à l'utilisateur : c'est une décision.
