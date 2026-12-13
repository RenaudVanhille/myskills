<!-- Fichier généré par scripts/build.py depuis skills/architecture-options/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `architecture-options`

[Tous les agents et skills](../README.md)

Propose et compare 2 ou 3 options d'architecture à partir d'un catalogue d'exigences : écarts de couverture, notes par critère justifiées, score pondéré et rang calculés par script, recommandation, puis ADR de la décision et un schéma draw.io par option. À utiliser pour proposer des architectures, comparer des scénarios ou documenter un choix d'architecture.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Catalogue d'exigences validé (exigences.json de requirements-catalog)
- Facultatif : le POS existant du SI (JSON ou CSV de urbanization-map, ou note Markdown avec tableau), dans le dossier ou dans le vault Obsidian du workflow (vault:&lt;chemin&gt;)
- Description JSON des options : title, context, audience, requirements, pos, hosting (qualifications, refs), criteria, options (id, name, summary, provider, components, flows, gaps, placement, wa_accept, scores, score_notes, pros, cons, risks), recommendation, decision
- Après la revue : decision.json, le choix de l'utilisateur (option, by, why, date, refs)

## Sorties

- &lt;nom&gt;.md : comparaison pour la revue (synthèse et rang, critères et notes, écarts aux exigences, détail des options, recommandation, décision)
- schemas/architectures.json : description draw.io, une page par option, à construire avec drawio_build.py
- adr-architecture.md : décision d'architecture, quand decision est renseignée ou --decision donné
- tracabilite.md, tracabilite.csv : matrice exigence, couverture par option, composants de l'option retenue (ou recommandée)
- schemas/option-&lt;id&gt;.cloud.json : description cloud_build.py d'une option qui a un provider (icônes officielles)
- schemas/option-&lt;id&gt;.wa.md : revue Well-Architected des piliers d'une option cloud (wa_check.py du skill well-architected-review)
- schemas/pos-option-&lt;id&gt;.json : POS cible de chaque option (statuts des applications touchées), écrit par pos_impact.py (urbanization-map), à construire avec pos_build.py

## Scripts

### `options_build.py`

Vérifie les références aux exigences, calcule le score pondéré et le rang de chaque option, élimine celles qui laissent une exigence indispensable non couverte, signale une recommandation qui ne suit pas le classement, puis écrit la comparaison, la description des schémas et l'ADR ; écrit la matrice de traçabilité exigence, option, composant (tracabilite.md, tracabilite.csv) et, pour une option avec provider, la description cloud_build.py de son schéma aux icônes officielles et sa revue Well-Architected des piliers (wa_check.py de well-architected-review) (constats par pilier dans la comparaison, constats de l'option retenue dans l'ADR). Avec le POS du SI, vérifie le placement de chaque option (pos_impact.py d'urbanization-map), en compte les impacts (créations, évolutions, remplacements, redondances, flux entre zones) et écrit son POS cible.

```text
uv run scripts/options_build.py options.json [--decision decision.json] [--out-dir DOSSIER] | --schema ; uv run scripts/options_build.py options.json --draft [--requirements exigences.json]
```

| Option | Effet |
| --- | --- |
| `options.json` | description des options ; requirements est relatif à ce fichier |
| `--decision` | décision de l'utilisateur après la revue (option, by, why, date, refs, comme le champ decision) : n'écrit que l'ADR, sans toucher la comparaison validée |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--draft` | écrit un brouillon d'options.json (absent) depuis le catalogue : critères pondérés, qualifications d'hébergeur exigées (hosting), deux options à décrire, recommandation ; le rapport liste les hébergeurs qualifiés et les exigences indispensables |
| `--requirements` | avec --draft : catalogue d'exigences, relatif au .json (défaut : exigences.json) |

Codes de sortie : 0 comparaison produite sans erreur (avertissements possibles) ; 1 description invalide, exigence ou composant inconnu, note manquante ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`urbanization-map`](urbanization-map.md) (`pos_impact.py`, facultatif) : placement de chaque option dans le POS du SI, impacts et POS cibles ; erreur si la description a un pos.
- Utilise [`well-architected-review`](well-architected-review.md) (`wa_check.py`, facultatif) : revue Well-Architected des piliers de chaque option cloud.
- Utilise [`cloud-architecture`](cloud-architecture.md) (`lib/providers.json`, obligatoire) : catalogue commun des hébergeurs.
- Passe la main à [`drawio-diagram`](drawio-diagram.md) : construire schemas/architectures.drawio avec drawio_build.py.
- Passe la main à [`diagram-export`](diagram-export.md) : exporter les pages en PNG et les relire.
- Passe la main à [`schema-designer`](../agents/schema-designer.md) : un schéma C4, cloud aux icônes officielles ou un modèle de menaces est demandé pour l'option retenue.
- Passe la main à [`decision-log`](decision-log.md) : noter la recommandation, soumettre la comparaison, puis la décision de l'utilisateur.
- Passe la main à [`urbanization-map`](urbanization-map.md) : construire le POS cible de chaque option avec pos_build.py.
- Passe la main à [`architecture-deck`](architecture-deck.md) : la décision est prise et les schémas exportés : assembler la présentation du dossier.
- Passe la main à [`solution-estimator`](../agents/solution-estimator.md) : la décision est prise : chiffrer l'option retenue (charge, infrastructure, run, coût total).
- Passe la main à [`cloud-architecture`](cloud-architecture.md) : construire le schéma aux icônes du fournisseur d'une option cloud (schemas/option-&lt;id&gt;.cloud.json).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **options-brouillon** : Brouillon d'options.json tiré du catalogue : critères pondérés, qualification SecNumCloud exigée détectée avec son exigence, hébergeurs qualifiés du catalogue, exigences indispensables ; jamais par-dessus un fichier, catalogue absent refusé.
- **options-pos** : Position des options dans le POS du SI : impacts, redondance, critère urbanisation, POS cible construit par pos_build.py.
- **options-pos-erreurs** : Placement refusé avec le nom le plus proche du POS : quartier, application, application déjà existante ; POS visé dans le vault sans vault déclaré, sans erreurs en cascade.
- **options-wa** : Revue Well-Architected des piliers à la définition des options : constats par pilier, gravité haute signalée, écart accepté avec sa raison, acceptation sans constat, constats de l'option retenue dans l'ADR.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/architecture-options/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/architecture-options/contract.json)
