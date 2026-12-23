<!-- Fichier généré par scripts/build.py depuis skills/ecodesign-review/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `ecodesign-review`

[Tous les agents et skills](../README.md)

Écoconception d'un service numérique selon le RGESN 2024 (78 critères, 9 thématiques) : grille à remplir critère par critère, taux de conformité par thématique, plan d'actions trié par priorité et déclaration d'écoconception ; empreinte carbone estimée de chaque option d'architecture à partir du dimensionnement (énergie et CO2e par an). À utiliser pour le critère environnemental d'un appel d'offres, une déclaration ou un audit d'écoconception, ou pour comparer l'empreinte des options.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Grille d'évaluation RGESN (evaluation.json) : statut et justification par critère, écrite d'abord par rgesn_review.py --draft
- Référentiel RGESN 2024 (references/rgesn-2024.json : 78 critères, thématique, question, objectif, contrôle, priorité, difficulté, condition d'application ; Licence Ouverte 2.0), lu par le script
- Pour l'empreinte : empreinte.json (une option par résultat de dimensionnement de capacity-sizing, hébergeur, pays) et les coefficients datés et sourcés de references/empreinte.json (méthode Cloud Carbon Footprint)
- Facultatif : exigences.json (requirements-catalog) pour vérifier les références

## Sorties

- &lt;nom&gt;.md : déclaration d'écoconception (taux de conformité global, par thématique et par priorité, plan d'actions trié, critères non applicables) ; &lt;nom&gt;.csv relu
- empreinte.md : énergie et émissions annuelles par option et par poste (calcul, mémoire, stockage, réseau), g CO2e pour 1 000 requêtes, option la plus sobre et écarts, méthode et sources

## Scripts

### `rgesn_review.py`

Évalue un service numérique contre le RGESN 2024 : avec --draft, écrit la grille des 78 critères (question, condition d'application, priorité ; --no-ml : critères d'entraînement et d'inférence non applicables) ; contrôle chaque critère évalué une fois, justification d'un non-conforme ou d'un non applicable, action et échéance d'un prioritaire non conforme, non-application refusée pour un critère applicable à tous, références connues ; calcule le taux de conformité global, par thématique et par priorité ; écrit la déclaration d'écoconception (plan d'actions trié par priorité puis difficulté) et le CSV relu. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).

```text
uv run scripts/rgesn_review.py evaluation.json [--out-dir DOSSIER] [--requirements exigences.json] | evaluation.json --draft [--service NOM] [--no-ml] | --schema
```

| Option | Effet |
| --- | --- |
| `evaluation.json` | grille d'évaluation |
| `--draft` | écrit la grille des 78 critères à évaluer, jamais par-dessus un fichier existant |
| `--service` | nom du service évalué (avec --draft) |
| `--no-ml` | avec --draft : critères d'entraînement et d'inférence (thématique Apprentissage) non applicables |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--requirements` | exigences.json : références des critères vérifiées |
| `--schema` | affiche le schéma JSON de la grille sur une ligne, puis s'arrête |

Codes de sortie : 0 déclaration écrite, ou grille écrite avec --draft ; 1 grille invalide, critère inconnu, en double, non évalué ou à évaluer, justification, action ou échéance manquante, non-application refusée, référence inconnue ; aucun fichier produit.

### `footprint.py`

Estime l'empreinte carbone annuelle de chaque option d'architecture à partir de son dimensionnement (résultat de capacity-sizing), selon la méthode de Cloud Carbon Footprint : énergie du calcul, de la mémoire, du stockage répliqué et du réseau, multipliée par le PUE de l'hébergeur, puis émissions par l'intensité carbone du pays ; par option et par poste, g CO2e pour 1 000 requêtes, option la plus sobre et écarts ; PUE, intensité ou taux d'usage propres exigent leur source ; dimensionnement sans serveur (0 vCPU) refusé. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).

```text
uv run scripts/footprint.py empreinte.json [--out empreinte.md] | --schema
```

| Option | Effet |
| --- | --- |
| `empreinte.json` | options à comparer, chemins des dimensionnements relatifs à ce fichier |
| `--out` | livrable (défaut : &lt;nom&gt;.md à côté du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 empreinte écrite (PUE par défaut d'un hébergeur hors liste en avertissement) ; 1 description invalide, option en double, dimensionnement illisible, pays sans intensité connue, valeur propre sans source ; aucun fichier produit.

## Liens avec les autres skills et agents

- Passe la main à [`capacity-sizing`](capacity-sizing.md) : aucune option n'a de dimensionnement : size_build.py avant footprint.py.
- Passe la main à [`architecture-dossier`](architecture-dossier.md) : la déclaration et l'empreinte sont prêtes : les reprendre dans la section environnement du mémoire technique ou du dossier.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **ecodesign-review** : RGESN 2024 : grille des 78 critères écrite par --draft (critères d'apprentissage non applicables avec --no-ml, 9.1 gardé), jamais réécrite ; grille remplie : taux global, par thématique et par priorité, plan d'actions trié ; grille invalide refusée d'un coup ; grille incohérente (doublon, critère inconnu, non-application refusée, action manquante, critères non évalués) refusée sans fichier. Empreinte : trois options classées (pays, PUE propre sourcé) ; description invalide ; option incohérente (dimensionnement absent, pays inconnu, valeur sans source).

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/ecodesign-review/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/ecodesign-review/contract.json)
