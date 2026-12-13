<!-- Fichier généré par scripts/build.py depuis skills/threat-model/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `threat-model`

[Tous les agents et skills](../README.md)

Prépare le modèle de menaces STRIDE d'une architecture décrite en JSON (celle des schémas cloud) : frontières de confiance, flux qui les traversent, une menace type par catégorie applicable avec sa mesure et son statut à compléter. À utiliser pour une analyse de sécurité d'une architecture cloud, d'une option d'architecture ou d'une infrastructure existante.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Description JSON de l'architecture, celle de cloud_build.py (skill cloud-architecture) : groupes, services typés, flux avec protocole
- Ou la description cloud d'une option d'architecture-options (schemas/option-&lt;id&gt;.cloud.json)

## Sorties

- &lt;sujet&gt;.threats.md : frontières de confiance, flux qui les traversent, une menace type par catégorie STRIDE applicable, mesure type ; après threat_review.py, menaces précisées, mesures retenues, statuts et menaces écartées avec leur raison
- &lt;sujet&gt;.threats.json : les mêmes menaces en données, auxquelles le modèle répond par un fichier de décisions

## Scripts

### `stride.py`

Prépare le modèle de menaces STRIDE à partir de la même description : frontières de confiance, flux qui les traversent, une menace type par catégorie applicable, avec mesure type et statut à compléter ; propose comme traité ce que la description prouve déjà (flux chiffré), et donne à chaque menace sa nature, son type, son flux et son chiffrement pour les règles de threat_review.py.

```text
uv run scripts/stride.py SUJET.json [--out SUJET.threats.md] [--all-flows] [--vault VAULT --folder DOSSIER_DU_VAULT [--option ID]] | --schema
```

| Option | Effet |
| --- | --- |
| `SUJET.json` | description de l'architecture (celle de cloud_build.py) |
| `--out` | fichier Markdown (défaut : &lt;sujet&gt;.threats.md) |
| `--all-flows` | analyser aussi les flux internes (défaut : ceux qui traversent une frontière) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--vault` | vault Obsidian où écrire aussi la note modele-menaces (compteurs, flux à risque), selon son ontologie |
| `--folder` | dossier des notes dans le vault, celui du workflow (Workflows/&lt;titre&gt;) ; avec --vault |
| `--option` | identifiant de l'option évaluée : relation evalue vers sa note Options/Option &lt;id&gt; du vault |

Codes de sortie : 0 modèle produit sans erreur ; 1 description illisible ou erreur.

### `threat_review.py`

Reporte dans le modèle STRIDE les décisions du modèle sur les menaces, données dans un court fichier JSON : règles groupées (catégorie, nature, type, élément, flux traversant ou chiffré) et décisions par menace (statut, mesure retenue, menace précisée, raison), plus les propositions de stride.py ; vérifie chaque décision et règle, réécrit &lt;sujet&gt;.threats.md depuis &lt;sujet&gt;.threats.json, compte les menaces par statut, par règle et celles encore à analyser.

```text
uv run scripts/threat_review.py DECISIONS.json [--out SUJET.threats.md] [--fail-undecided] | --schema
```

| Option | Effet |
| --- | --- |
| `DECISIONS.json` | décisions : model (le .threats.json de stride.py), rules (décisions groupées par critères), threats (par identifiant M001...), suggested |
| `--out` | modèle Markdown réécrit (défaut : celui de model, en .md) |
| `--fail-undecided` | erreur s'il reste des menaces à analyser |
| `--schema` | affiche le schéma JSON des décisions sur une ligne, puis s'arrête |

Codes de sortie : 0 décisions reportées dans le modèle ; 1 décisions invalides (menace inconnue, mesure ou raison manquante, identifiant décalé) ou modèle illisible.

## Liens avec les autres skills et agents

- Utilise [`cloud-architecture`](cloud-architecture.md) (`cloud_build.py`, obligatoire) : lire la description comme le schéma : types de services, groupes, frontières et numéros de flux F1, F2....
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Passe la main à [`cloud-architecture`](cloud-architecture.md) : schéma des menaces (cloud_build.py --view threats), mêmes numéros de flux.
- Passe la main à [`well-architected-review`](well-architected-review.md) : contrôler aussi les piliers Well-Architected du fournisseur.
- Passe la main à `utilisateur` : compléter avec lui les mesures retenues et les statuts des menaces.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **menaces-decisions** : Le modèle répond aux menaces de stride.py par un court fichier de décisions : threat_review.py les vérifie (menace inconnue, mesure ou raison manquante, identifiant décalé) et réécrit le tableau, menaces écartées à part.
- **menaces-regles** : Décisions groupées : stride.py propose comme traités les flux chiffrés et donne nature, type et flux de chaque menace ; threat_review.py applique les règles (catégorie, nature, type, élément, flux traversant ou non chiffré) après les décisions par identifiant, compte chaque règle, signale une règle qui ne couvre rien et refuse une règle sans mesure ou sur une menace inconnue.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/threat-model/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/threat-model/contract.json)
