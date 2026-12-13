<!-- Fichier généré par scripts/build.py depuis skills/api-contract/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `api-contract`

[Tous les agents et skills](../README.md)

Écrit les contrats d'interface d'une solution, OpenAPI 3.1 pour les opérations REST et AsyncAPI 3.0 pour les événements, à partir d'une description JSON courte : ressources, opérations, événements, composant porteur et exigences. Le script écrit le YAML, contrôle doublons, types, ressources, exigences et composants de l'option d'architecture, et relit chaque contrat. À utiliser pour concevoir ou documenter une API, un contrat d'interface, des échanges par événements ou les interfaces de l'option retenue.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Description JSON courte des interfaces (api_build.py --schema) : ressources, opérations REST, événements
- Facultatif : exigences.json (requirements-catalog) et options.json avec l'option retenue (architecture-options)
- Pour le chiffrage backend : abaques donnés avant le lancement (shared/schemas/abaques.schema.json, section backend) : ~/.myskills/abaques.json ou MYSKILLS_ABAQUES, references.abaques de mission.json, --abaques ; sans eux, valeurs par défaut à calibrer

## Sorties

- &lt;nom&gt;.openapi.yaml : contrat OpenAPI 3.1 des opérations REST
- &lt;nom&gt;.asyncapi.yaml : contrat AsyncAPI 3.0 des événements
- &lt;nom&gt;.api.md : tableaux des opérations, événements et ressources, couverture des exigences
- &lt;base&gt;.lots.json et &lt;base&gt;.md (api_breakdown.py) : lots backend à trois points au format de solution-estimate, avec le réemploi déduit, et leur découpage pour la revue
- &lt;nom&gt;.seq-&lt;exigence&gt;.mmd et &lt;nom&gt;.sequences.md : un diagramme de séquence Mermaid par exigence portée (api_sequences.py)
- ecarts-api.md : ruptures et ajouts compatibles entre le contrat validé et sa copie de travail d'une évolution (api_diff.py)

## Scripts

### `api_build.py`

Écrit les contrats OpenAPI 3.1 et AsyncAPI 3.0 d'une description courte et les contrôle : noms uniques, une opération par méthode et chemin, types et ressources connus, champs obligatoires déclarés, pas de corps pour GET et DELETE, exigences citées présentes, composant porteur présent dans l'option, exigence fonctionnelle indispensable sans interface et écriture sans sécurité signalées ; relit chaque YAML écrit et résout chaque $ref ; avec --draft, ébauche de la description tirée du glossaire et des exigences fonctionnelles (ressources, opérations, refs, composant porteur), à relire.

```text
uv run scripts/api_build.py API.json [--out-dir DOSSIER] [--draft --requirements exigences.json [--options options.json --option ID]] | --schema
```

| Option | Effet |
| --- | --- |
| `API.json` | description des interfaces |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--draft` | écrit seulement une ébauche de API.json (jamais par-dessus un fichier existant) : ressources du glossaire, une opération par exigence fonctionnelle à verbe reconnu |
| `--requirements` | exigences.json (requirements-catalog), pour --draft |
| `--options` | options.json, pour --draft : composant porteur de chaque opération |
| `--option` | option retenue, avec --options |

Codes de sortie : 0 contrats écrits et relus (avertissements possibles : exigence sans interface, écriture sans sécurité, ressource inutilisée) ; avec --draft, ébauche écrite ; 1 description invalide, type ou ressource inconnus, doublon, exigence ou composant absents, relecture en échec ; aucun fichier produit sauf en cas d'échec de relecture ; avec --draft, description existante, exigences illisibles ou aucune opération tirée.

### `api_breakdown.py`

Découpe le backend décrit par les interfaces en lots de chiffrage à trois points : un lot par ressource (modèle, persistance, migrations ; complexité selon le nombre de champs), par opération (selon la méthode, montée d'un cran pour une grosse ressource reçue ou beaucoup d'erreurs métier), par événement et par système externe relié dans l'option (intégration), plus les lots transverses du backend (socle, authentification si l'API est sécurisée, messagerie s'il y a des événements, observabilité, tests d'intégration par opération) ; déclare le réemploi entre fonctionnalités (opération de même forme qu'une précédente, ou sur une ressource déjà exposée : reuse avec sa part et sa base) ; contrôle les lots contre le schéma de solution-estimate et écrit les lots et leur découpage. Jours tirés des abaques donnés avant le lancement (utilisateur, mission, --abaques), sinon de valeurs par défaut à calibrer, signalées.

```text
uv run scripts/api_breakdown.py api.json [--out decoupage-back] [--abaques ABAQUES.json] | --schema
```

| Option | Effet |
| --- | --- |
| `api.json` | description des interfaces d'api_build.py (validée contre son schéma) ; son option d'architecture (source) donne les systèmes externes à intégrer |
| `--out` | chemin des fichiers produits, sans extension (défaut : decoupage-back à côté de api.json) |
| `--abaques` | abaques propres (section backend), après ceux de l'utilisateur (~/.myskills/abaques.json ou MYSKILLS_ABAQUES) et de la mission (references.abaques) |
| `--schema` | affiche le schéma JSON de la description des interfaces sur une ligne, puis s'arrête |

Codes de sortie : 0 lots et découpage écrits (avertissements possibles : abaques par défaut, option non citée) ; 1 description ou abaques invalides, ressource inconnue, option introuvable, lots hors du schéma de solution-estimate ; aucun fichier produit.

### `api_sequences.py`

Écrit un diagramme de séquence Mermaid par exigence citée par les interfaces : client, composants porteurs (libellés de l'option), appel et réponse par opération, message asynchrone par événement ; chaque description passe par mermaid_build.py (mermaid-diagram), qui contrôle références et identifiants ; écrit aussi l'index Markdown des séquences.

```text
uv run scripts/api_sequences.py api.json [--out-dir DOSSIER] [--only EF-001,EF-002] | --schema
```

| Option | Effet |
| --- | --- |
| `api.json` | description des interfaces d'api_build.py (validée contre son schéma) |
| `--out-dir` | dossier des fichiers produits (défaut : celui d'api.json) |
| `--only` | exigences à dessiner, séparées par des virgules |
| `--schema` | affiche le schéma de la description des interfaces sur une ligne |

Codes de sortie : 0 séquences écrites (rendu à vérifier avec diagram-export --check) ; 1 description invalide, mermaid-diagram absent, exigence de --only portée par aucune interface, aucune exigence citée, diagramme refusé par mermaid_build.py ; aucun fichier produit.

### `api_diff.py`

Compare l'api.json validé et sa copie de travail d'une évolution : ruptures de contrat (opération retirée, méthode ou chemin changé, requête ou réponse changée, champ retiré ou de type changé, champ rendu obligatoire dans une ressource reçue, valeur d'énumération retirée, événement retiré ou de canal, de charge ou de sens changés, sécurité changée) et ajouts compatibles ; version majeure à monter signalée s'il y a une rupture ; avec --start, copie la référence dans la copie de travail ; les deux descriptions sont validées contre le schéma d'api_build.py.

```text
uv run scripts/api_diff.py REFERENCE.json COPIE.json [--schema] [--start] [--out ecarts-api.md]
```

| Option | Effet |
| --- | --- |
| `REFERENCE.json` | api.json validé (référence) |
| `COPIE.json` | copie de travail qui reçoit les changements |
| `--start` | copie la référence dans COPIE.json si elle manque, puis s'arrête |
| `--out` | écart en Markdown (ruptures, ajouts compatibles) |
| `--schema` | affiche le schéma JSON des descriptions comparées sur une ligne, puis s'arrête |

Codes de sortie : 0 écart calculé (et écrit avec --out), ou copie de travail créée avec --start ; 1 description illisible ou non conforme au schéma d'api_build.py.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : valider options.json et reprendre les composants de l'option.
- Utilise [`solution-estimate`](solution-estimate.md) (`estimate_build.py`, facultatif) : contrôler les lots backend contre le schéma des lots du chiffrage.
- Utilise [`mermaid-diagram`](mermaid-diagram.md) (`mermaid_build.py`, obligatoire) : écrire et contrôler chaque diagramme de séquence.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Passe la main à [`architecture-review`](architecture-review.md) : les interfaces doivent être revues avec l'architecture (traçabilité, dépendances synchrones).
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : les contrats doivent être livrés dans un dossier Word, HTML ou XWiki.
- Passe la main à `utilisateur` : une exigence fonctionnelle indispensable n'a pas d'interface : l'ajouter ou dire qu'elle est hors API.
- Passe la main à [`backend-estimator`](../agents/backend-estimator.md) : un chiffrage du backend est demandé : découper et estimer les lots depuis les interfaces.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **api-ebauche** : Ébauche d'api.json tirée du glossaire (acteurs écartés) et des exigences fonctionnelles à verbe reconnu : POST, action sur la ressource quand le chemin est pris, composant porteur de l'option ; construite puis découpée sans retouche ; jamais par-dessus un fichier, option inconnue refusée.
- **api-ecart** : Évolution d'un contrat validé : opération retirée, champ obligatoire ajouté dans une ressource reçue et type changé en ruptures, opération et valeur ajoutées compatibles, version majeure à monter ; description invalide refusée.
- **sequences-api** : Séquences par exigence tirées d'api.json : libellés des composants de l'option, appel et réponse par opération, événement asynchrone vers la file ; exigence de --only absente refusée sans fichier.
- **decoupage-back** : Découpage du backend depuis les interfaces : un lot par ressource, opération, événement et système externe de l'option, lots transverses, réemploi déduit (même ressource), abaques par défaut signalés ; abaques fournis par --abaques puis par la mission ; abaques et description invalides refusés sans fichier ; lots repris par le brouillon du chiffrage à la place des lots globaux, réemploi renuméroté.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/api-contract/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/api-contract/contract.json)
