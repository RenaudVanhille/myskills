<!-- Fichier généré par scripts/build.py depuis skills/access-matrix/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `access-matrix`

[Tous les agents et skills](../README.md)

Matrice des droits d'une solution : rôles, ressources, actions permises et leur périmètre (ses données, son équipe, tout), données sensibles, séparation des tâches et cumuls interdits, reliés aux exigences et aux opérations des API. Le script signale droit trop large, ressource sans responsable et opération sans rôle, et écrit les tests d'accès permis et refusés. À utiliser pour des habilitations, un RBAC ou « qui peut faire quoi », pas pour les menaces (threat-model).

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Description JSON de la matrice (droits.json), écrite d'abord par access_build.py --draft : rôles, ressources, droits et périmètre, séparation des tâches, opérations
- Facultatif : api.json (api-contract) et modele.json (data-model) pour le brouillon, exigences.json (requirements-catalog) pour vérifier les références

## Sorties

- &lt;nom&gt;.md : matrice rôles et ressources, droits à justifier, séparation des tâches, rôles par opération d'API, responsables
- &lt;nom&gt;.csv : un droit par ligne, séparateur point-virgule, relu par le script
- &lt;nom&gt;.recette.json : cas de test d'accès permis, refusés et hors périmètre, au format des cas de test-plan

## Scripts

### `access_build.py`

Avec --draft, tire ressources, données personnelles et opérations d'api.json et modele.json ; sinon contrôle rôles, ressources, exigences et opérations cités, refuse un accès large à une donnée sensible sans raison, un cumul d'actions à séparer, une ressource ou une opération sans rôle ; écrit la matrice, le CSV et les cas de test d'accès.

```text
uv run scripts/access_build.py droits.json --draft [--api api.json] [--model modele.json] [--title TITRE] | droits.json [--requirements exigences.json] [--out-dir DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `droits.json` | matrice des droits |
| `--draft` | écrit le brouillon, jamais par-dessus un fichier existant |
| `--api` | avec --draft : description des interfaces (api-contract) |
| `--model` | avec --draft : modèle de données (data-model) |
| `--title` | avec --draft : titre de la matrice |
| `--requirements` | exigences.json : exigences citées vérifiées |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--schema` | affiche le schéma JSON de la matrice sur une ligne, puis s'arrête |

Codes de sortie : 0 brouillon ou matrice écrite ; ressource sans responsable ou sans exigence en avertissement ; 1 description invalide, rôle, ressource ou exigence inconnu, droit en double, accès large non justifié, cumul interdit, ressource ou opération sans rôle ; aucun fichier produit.

## Liens avec les autres skills et agents

- Passe la main à [`test-plan`](test-plan.md) : les cas d'accès rejoignent le plan de recette.
- Passe la main à [`api-contract`](api-contract.md) : une opération n'a pas de rôle ou doit cesser d'être publique.
- Passe la main à [`threat-model`](threat-model.md) : un accès large à une donnée sensible reste nécessaire : l'étudier comme menace.
- Passe la main à `utilisateur` : un droit ou un cumul n'est pas tranché par les documents.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **access-matrix** : Matrice des droits : brouillon tiré des API et du modèle de données ; cumul interdit, accès large non justifié, rôle sans droit, exigence inconnue et opération sans rôle refusés sans fichier ; tests d'accès permis, refusés et hors périmètre.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/access-matrix/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/access-matrix/contract.json)
