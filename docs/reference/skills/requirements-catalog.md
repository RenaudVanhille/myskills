<!-- Fichier généré par scripts/build.py depuis skills/requirements-catalog/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `requirements-catalog`

[Tous les agents et skills](../README.md)

Extrait des documents d'un projet (cahier des charges, comptes rendus, spécifications convertis en Markdown) le catalogue des exigences fonctionnelles et non fonctionnelles, avec identifiants stables, priorité, mesure et citation de la source vérifiée par script, puis l'exporte en Markdown et CSV. À utiliser pour recenser, tracer ou exporter les exigences d'un projet.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Documents en Markdown (sortie de doc-to-markdown) dans un dossier sources
- Description JSON des exigences : title, sources, requirements (id repris des documents ou EF-001 / SECU-01, PERF-01... par catégorie, nature, title, text, priority, category ou domain, metric, sources avec citation, questions, status), ignored, glossary (terme, définition, synonymes)

## Sorties

- &lt;nom&gt;.md : catalogue pour la revue (exigences fonctionnelles, non fonctionnelles, questions, exigences déduites, retirées, phrases écartées, glossaire avec les exigences qui emploient chaque terme) ; chaque source est un lien Markdown vers le document, à la section de la ligne citée
- &lt;nom&gt;.csv : même catalogue pour un tableur (séparateur ;, UTF-8 avec BOM)
- ecarts-exigences.md : écart entre le catalogue validé et sa copie de travail d'une évolution (req_diff.py)
- phases.md (phases_build.py, facultatif) : phases de livraison, objectif, date cible et exigences de chaque phase ; phases.json en est la description, reprise par le chiffrage et le planning

## Scripts

### `req_build.py`

Vérifie chaque citation dans son document et en donne la ligne, repère les phrases des sources reprises par aucune exigence (phrases normatives par la regex ; avec --candidates et son tri par un modèle léger, les phrases qu'il tient pour des exigences), signale une exigence renumérotée alors que sa source porte un identifiant, doublons, exigences non mesurables et dimensions de volumétrie absentes (utilisateurs, pic, débit, données, croissance, conservation), puis écrit le catalogue en Markdown et en CSV ; avec --draft, écrit d'abord le brouillon de la description (une exigence par phrase normative des sources, citation exacte, identifiant du document, nature, catégorie, priorité et mesure déduites) que le modèle trie.

```text
uv run scripts/req_build.py exigences.json [--out-dir DOSSIER] [--candidates [FICHIER]] [--triage FICHIER] | exigences.json --draft [--sources DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `exigences.json` | description des exigences ; le dossier sources est relatif à ce fichier |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--candidates` | écrit les phrases non reprises, avec la consigne de tri, pour un sous-agent de niveau simple (défaut : &lt;nom&gt;.candidats.json à côté du .json) |
| `--triage` | tri de ces phrases, objet JSON clé -&gt; true (exigence) ou false, validé (défaut : &lt;nom&gt;.tri.json à côté du .json, lu s'il existe) ; il décide seul pour les phrases triées |
| `--draft` | écrire le brouillon de la description, sans réécrire un fichier existant : une exigence par phrase normative des sources, à trier |
| `--sources` | avec --draft : dossier des sources, relatif au .json (défaut : sources) |

Codes de sortie : 0 catalogue produit sans erreur (avertissements possibles) ; 1 description invalide, citation introuvable ou autre erreur ; aucun fichier produit.

### `req_diff.py`

Compare le catalogue validé et sa copie de travail d'une évolution : exigences ajoutées, retirées (absentes ou sorties du périmètre retenu) et modifiées champ par champ (texte, priorité, mesure, catégorie, nature, domaine, titre), exigence ajoutée sans source signalée ; avec --domains, contextes bornés qui portent chaque exigence changée et exigence ajoutée sans contexte ; avec --start, copie la référence dans la copie de travail ; les deux catalogues sont validés contre le schéma de req_build.py.

```text
uv run scripts/req_diff.py REFERENCE.json COPIE.json [--schema] [--start] [--domains domaines.json] [--out ecarts.md]
```

| Option | Effet |
| --- | --- |
| `REFERENCE.json` | catalogue validé (exigences.json de référence) |
| `COPIE.json` | copie de travail qui reçoit les changements |
| `--start` | copie la référence dans COPIE.json si elle manque, avec les documents cités par ses exigences (dans le dossier sources de la copie), puis s'arrête |
| `--domains` | domaines.json (domain-design) : contextes bornés qui portent les exigences changées |
| `--out` | écart en Markdown (ajoutées, modifiées, retirées) |
| `--schema` | affiche le schéma JSON des descriptions comparées sur une ligne, puis s'arrête |

Codes de sortie : 0 écart calculé (et écrit avec --out), ou copie de travail créée avec --start ; 1 catalogue illisible ou non conforme au schéma de req_build.py, ou domaines.json invalide.

### `phases_build.py`

Phases de livraison facultatives (Phase 1, Phase 2...) : avec --draft, brouillon d'une phase par priorité depuis le catalogue ; valide phases.json et le catalogue (schéma de req_build.py), contrôle chaque exigence (connue, du périmètre, dans une seule phase), qu'aucune exigence retenue n'est sans phase, l'ordre des dates cibles et les indispensables repoussés, puis écrit phases.md (synthèse par phase et détail).

```text
uv run scripts/phases_build.py phases.json [--out phases.md] | phases.json --draft [--requirements exigences.json] | --schema
```

| Option | Effet |
| --- | --- |
| `phases.json` | phases de livraison (identifiants PH1, PH2... repris par le chiffrage et le planning) |
| `--draft` | écrit le brouillon de phases.json (une phase par priorité), jamais par-dessus un fichier existant |
| `--requirements` | avec --draft : catalogue d'exigences, relatif à phases.json (défaut exigences.json) |
| `--out` | Markdown produit (défaut : phases.md, à la racine du workflow si phases.json est dans donnees/) |
| `--schema` | affiche le schéma JSON de phases.json sur une ligne, puis s'arrête |

Codes de sortie : 0 phases valides (phases.md écrit) ou brouillon écrit ; 1 description ou catalogue invalide, exigence inconnue, en double ou du périmètre sans phase.

## Liens avec les autres skills et agents

- Utilise [`domain-design`](domain-design.md) (`domain_build.py`, facultatif) : req_diff.py --domains : valider domaines.json contre son schéma.
- Passe la main à [`doc-to-markdown`](doc-to-markdown.md) : les documents ne sont pas encore en Markdown.
- Passe la main à [`architecture-options`](architecture-options.md) : le catalogue est validé : proposer des architectures.
- Passe la main à [`decision-log`](decision-log.md) : noter les choix (exigence déduite, phrase écartée, priorité) et soumettre le catalogue à la revue.
- Passe la main à [`solution-estimate`](solution-estimate.md) : les phases sont validées : chiffrer par phase (releases de chiffrage.json).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **exigences-ecart** : Évolution d'un catalogue validé : copie de travail par --start, exigences ajoutées, retirées et modifiées champ par champ, contextes bornés touchés, ajout sans source signalé ; catalogue invalide refusé.
- **phases-livraison** : Phases de livraison facultatives : brouillon d'une phase par priorité, phases validées contre le catalogue (phases.md), exigence inconnue (valeur proche proposée), en double ou sans phase refusées, dates dans le désordre signalées.
- **exigences-tri** : Tri des phrases non reprises par un modèle léger : --candidates écrit la consigne et les phrases, le tri décide seul (phrase au présent signalée, phrase normative écartée), un tri invalide est refusé.
- **exigences-erreurs** : Description non conforme, citation inventée, document mal nommé et exigences oubliées : refusés avec le chemin, la ligne proche et les phrases non reprises.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/requirements-catalog/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/requirements-catalog/contract.json)
