<!-- Fichier généré par scripts/build.py depuis skills/domain-design/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `domain-design`

[Tous les agents et skills](../README.md)

Définit les domaines d'une solution selon le DDD stratégique : sous-domaines cœur, support et génériques, contextes bornés (entités possédées, exigences, équipe, langage), carte des contextes (client-fournisseur, couche anticorruption, événements...). Le script contrôle le découpage, calcule cohésion et couplage, recommande le style par une grille (monolithe modulaire, mixte ou microservices, et seulement si le projet s'y prête), dessine la carte en draw.io et prépare les composants de chaque style pour architecture-options. À utiliser pour découper un domaine, définir des bounded contexts, décider monolithe ou microservices.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Les exigences (exigences.json de requirements-catalog) et, sur un existant, le modèle de données actuel (modele.json de data-model)
- Description JSON du découpage (domain_build.py --schema) : sous-domaines, contextes bornés (entités, exigences, équipe, langage, besoins propres), carte des contextes, facteurs de la grille de style

## Sorties

- &lt;nom&gt;.md : style recommandé et grille, sous-domaines, contextes et leur langage, carte des contextes, couplage, points d'attention
- &lt;nom&gt;.styles.json : composants et flux du monolithe modulaire, du mixte et des microservices, au format d'options.json
- &lt;nom&gt;.carte.drawio : carte des contextes (une colonne par sous-domaine), et son image avec --export

## Scripts

### `domain_build.py`

Vérifie sous-domaines, contextes, exigences et entités citées, un seul contexte propriétaire par entité ; calcule cohésion et couplage entre contextes, signale dépendance absente de la carte, cycle, noyau partagé, exigence fonctionnelle sans contexte ; calcule le style recommandé (monolithe modulaire, mixte, microservices) et les contextes à extraire avec la grille ; écrit le document, les squelettes de composants vérifiés contre le schéma d'options.json et la carte des contextes contrôlée par drawio_build.py.

```text
uv run scripts/domain_build.py DOMAINES.json [--out-dir DOSSIER] [--export png|svg] [--vault VAULT --folder DOSSIER_DU_VAULT] | --schema
```

| Option | Effet |
| --- | --- |
| `DOMAINES.json` | description du découpage |
| `--out-dir` | dossier des fichiers produits (défaut : celui de la description) |
| `--export` | exporter aussi la carte des contextes en image (diagram-export) |
| `--vault` | vault Obsidian où écrire aussi une note decoupage-domaines et une note contexte-borne par contexte, selon son ontologie |
| `--folder` | dossier des notes dans le vault, celui du workflow (Workflows/&lt;titre&gt;) ; avec --vault |
| `--schema` | affiche le schéma de la description sur une ligne |

Codes de sortie : 0 document, squelettes et carte écrits (avertissements possibles : dépendance hors carte, cycle, entité sans contexte, grille incomplète) ; 1 description invalide, identifiant en double, sous-domaine, contexte, exigence ou entité inconnus, entité possédée par deux contextes ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`data-model`](data-model.md) (`model_build.py`, facultatif) : valider la description du modèle de données (entités, relations).
- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : vérifier les squelettes de composants de chaque style contre le schéma d'options.json.
- Utilise [`drawio-diagram`](drawio-diagram.md) (`drawio_build.py`, facultatif) : dessiner et contrôler la carte des contextes.
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Passe la main à [`data-model`](data-model.md) : découpage validé : modèle de données de chaque contexte (champ context des entités, schéma par contexte, clé étrangère entre contextes signalée).
- Passe la main à [`architecture-options`](architecture-options.md) : options à comparer : partir des squelettes de &lt;nom&gt;.styles.json (style recommandé et une alternative).
- Passe la main à [`api-contract`](api-contract.md) : contrats des relations de la carte (API de l'amont, événements publiés).
- Passe la main à [`architecture-review`](architecture-review.md) : contrôler une architecture contre le découpage (domains, règles DOM-).
- Passe la main à [`diagram-export`](diagram-export.md) : image de la carte demandée après coup.
- Passe la main à `utilisateur` : facteur de la grille inconnu (équipes, maturité DevOps, cohérence exigée) : la question à poser, une seule fois.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **domaines-decoupage** : Découpage en domaines : une équipe, un contexte aux besoins propres, DevOps moyen : monolithe modulaire avec la déclaration extraite (mixte) ; quatre équipes, DevOps fort, besoins propres : microservices. Couplage calculé sur le modèle de données, squelettes des styles conformes à options.json, carte draw.io contrôlée ; entité possédée deux fois, sous-domaine et exigence inconnus, clé mal écrite refusés sans fichier produit.
- **domaines-vault** : Découpage versé au vault du workflow : note decoupage-domaines et une note contexte-borne par contexte, reliées aux exigences et au contexte amont, conformes à l'ontologie (vault_check --strict).

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/domain-design/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/domain-design/contract.json)
