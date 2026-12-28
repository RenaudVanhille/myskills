<!-- Fichier généré par scripts/build.py depuis skills/data-migration/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `data-migration`

[Tous les agents et skills](../README.md)

Prépare la reprise des données d'une application existante vers la nouvelle : correspondance champ à champ, règles de transformation et de transcodage, données écartées, contrôles de rapprochement, répétitions, ordre et durée de chargement, bascule heure par heure et retour arrière. Le script propose la correspondance et refuse un champ oublié. À utiliser pour un plan de reprise de données ou de bascule, pas pour décider du sort des applications (migration-assessment).

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Modèles de données source et cible (modele.json de data-model ; pour une base existante, tiré de son SQL par model_import.py)
- Description JSON du plan (reprise.json), écrite d'abord par migration_build.py --draft : correspondance, règles, données écartées, volumes, répétitions, bascule

## Sorties

- &lt;nom&gt;.md : correspondance champ à champ, données non reprises, ordre de chargement, contrôles de rapprochement, répétitions, bascule heure par heure et retour arrière
- &lt;nom&gt;.csv : correspondance, séparateur point-virgule, relue par le script

## Scripts

### `migration_build.py`

Avec --draft, rapproche par les noms les entités et champs des modèles source et cible et liste les restes à traiter ; sinon contrôle le plan : chaque entité et champ source repris ou écarté avec sa raison, champs cible obligatoires alimentés, types compatibles avec la règle, tables de transcodage, dédoublonnage, données personnelles protégées en répétition ; calcule l'ordre et la durée de chargement, la bascule et le dernier moment du retour arrière ; déduit les contrôles de rapprochement ; écrit &lt;nom&gt;.md et &lt;nom&gt;.csv.

```text
uv run scripts/migration_build.py reprise.json --draft --source ID=modele.json [--source ID2=modele2.json] --target modele.json [--title TITRE] | reprise.json [--out-dir DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `reprise.json` | plan de reprise ; ses chemins sont relatifs à ce fichier |
| `--draft` | écrit le brouillon, jamais par-dessus un fichier existant |
| `--source` | avec --draft : identifiant et modele.json d'un système source, répétable |
| `--target` | avec --draft : modele.json de la cible |
| `--title` | avec --draft : titre du plan |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--schema` | affiche le schéma JSON du plan sur une ligne, puis s'arrête |

Codes de sortie : 0 brouillon ou plan écrit ; volumes, débit ou fenêtre à revoir en avertissement ; 1 plan invalide, champ ou entité oublié, inconnu ou incompatible, bascule incohérente ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`data-model`](data-model.md) (`model_build.py`, facultatif) : valider les modèles source et cible contre leur schéma.
- Passe la main à [`data-model`](data-model.md) : le modèle source ou cible manque : model_import.py depuis le SQL de l'existant, model_build.py pour la cible.
- Passe la main à [`data-protection`](data-protection.md) : des données personnelles sont reprises : durées de conservation et base légale à vérifier avant de les charger.
- Passe la main à [`solution-estimate`](solution-estimate.md) : la reprise se chiffre : un lot par système source, les répétitions et la bascule.
- Passe la main à `utilisateur` : le sort d'une donnée source ou la fenêtre d'arrêt n'est pas tranché par les documents.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **data-migration** : Plan de reprise : brouillon rapproché par les noms, champs oubliés listés ; plan contrôlé (relation 1-n de la cible comprise), ordre et durée de chargement, bascule et retour arrière calculés ; champ oublié, inconnu, obligatoire non alimenté, copie de types incompatibles, données réelles ou pseudonymisées sans protection et bascule sans décision refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/data-migration/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/data-migration/contract.json)
