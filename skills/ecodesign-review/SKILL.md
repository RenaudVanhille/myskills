---
name: ecodesign-review
description: "Écoconception d'un service numérique selon le RGESN 2024 (78 critères, 9 thématiques) : grille à remplir critère par critère, taux de conformité par thématique, plan d'actions trié par priorité et déclaration d'écoconception ; empreinte carbone estimée de chaque option d'architecture à partir du dimensionnement (énergie et CO2e par an). À utiliser pour le critère environnemental d'un appel d'offres, une déclaration ou un audit d'écoconception, ou pour comparer l'empreinte des options."
---

# ecodesign-review

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Le script
écrit la grille et calcule ; vous jugez chaque critère. Ne relisez pas les
fichiers produits : lisez le rapport. Depuis le 22 août 2026, tout marché
public comporte un critère ou une clause environnementale (loi Climat et
résilience, article 35) : la déclaration et l'empreinte nourrissent la
section environnement du mémoire technique.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Grille d'évaluation RGESN (evaluation.json) : statut et justification par critère, écrite d'abord par rgesn_review.py --draft ; Référentiel RGESN 2024 (references/rgesn-2024.json : 78 critères, thématique, question, objectif, contrôle, priorité, difficulté, condition d'application ; Licence Ouverte 2.0), lu par le script ; Pour l'empreinte : empreinte.json (une option par résultat de dimensionnement de capacity-sizing, hébergeur, pays) et les coefficients datés et sourcés de references/empreinte.json (méthode Cloud Carbon Footprint) ; Facultatif : exigences.json (requirements-catalog) pour vérifier les références.
- **Sorties** : <nom>.md : déclaration d'écoconception (taux de conformité global, par thématique et par priorité, plan d'actions trié, critères non applicables) ; <nom>.csv relu ; empreinte.md : énergie et émissions annuelles par option et par poste (calcul, mémoire, stockage, réseau), g CO2e pour 1 000 requêtes, option la plus sobre et écarts, méthode et sources.
- **`rgesn_review.py`** : Évalue un service numérique contre le RGESN 2024 : avec --draft, écrit la grille des 78 critères (question, condition d'application, priorité ; --no-ml : critères d'entraînement et d'inférence non applicables) ; contrôle chaque critère évalué une fois, justification d'un non-conforme ou d'un non applicable, action et échéance d'un prioritaire non conforme, non-application refusée pour un critère applicable à tous, références connues ; calcule le taux de conformité global, par thématique et par priorité ; écrit la déclaration d'écoconception (plan d'actions trié par priorité puis difficulté) et le CSV relu. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema). Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **`footprint.py`** : Estime l'empreinte carbone annuelle de chaque option d'architecture à partir de son dimensionnement (résultat de capacity-sizing), selon la méthode de Cloud Carbon Footprint : énergie du calcul, de la mémoire, du stockage répliqué et du réseau, multipliée par le PUE de l'hébergeur, puis émissions par l'intensité carbone du pays ; par option et par poste, g CO2e pour 1 000 requêtes, option la plus sobre et écarts ; PUE, intensité ou taux d'usage propres exigent leur source ; dimensionnement sans serveur (0 vCPU) refusé. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema). Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `capacity-sizing` : aucune option n'a de dimensionnement : size_build.py avant footprint.py.
- **Passe la main** au skill `architecture-dossier` : la déclaration et l'empreinte sont prêtes : les reprendre dans la section environnement du mémoire technique ou du dossier.

## 1. Évaluer le service contre le RGESN

```bash
uv run scripts/rgesn_review.py evaluation.json --draft --service "Portail" --no-ml
```

La grille donne les 78 critères (`_critere`, `_application` : quand le
critère ne s'applique pas, `_priorite`), au statut `a-evaluer` ; `--no-ml`
marque non applicables les critères d'entraînement et d'inférence quand le
service n'a pas d'algorithme d'apprentissage. Pour chaque critère, à partir
des exigences, de l'option retenue, des maquettes et du dimensionnement :

- `status` : `conforme` (la solution proposée le respecte), `non-conforme`,
  `en-cours` (engagement pris, preuve à venir) ou `non-applicable` ;
- `why` : le constat ou la raison, obligatoire sauf pour un conforme ;
  non applicable seulement si la condition `_application` est remplie ;
- pour un non-conforme : `action` et `due` (AAAA-MM-JJ), obligatoires pour
  un critère prioritaire ; `refs` vers les exigences liées.

Le détail d'un critère (objectif, contrôle attendu, métiers) est dans
`references/rgesn-2024.json` : ne le lisez que pour un critère douteux.
Ne promettez pas un conforme que la solution chiffrée ne tient pas.

```bash
uv run scripts/rgesn_review.py evaluation.json --requirements exigences.json
```

Le script écrit `evaluation.md` (déclaration d'écoconception : taux global,
par thématique et par priorité, plan d'actions trié, non applicables) et
`evaluation.csv`.

## 2. Comparer l'empreinte carbone des options

Il faut le dimensionnement de chaque option (`capacity-sizing`,
`<nom>.result.json`). Dans `empreinte.json`, une option par
dimensionnement : `provider` (un hébergeur de `shared/providers.json` : coefficients propres pour AWS, Azure et Bleu, Google Cloud et S3NS, PUE par défaut de 1,5 ailleurs, à remplacer par celui publié), `country`
(code ISO du centre de données, défaut `FR`) ; un PUE, une intensité
carbone ou un taux d'usage propres (`pue`, `grid`, `cpu_utilization`) ne
s'écrivent qu'avec leur source dans `basis` (rapport de l'hébergeur).

```bash
uv run scripts/footprint.py empreinte.json
```

Le script écrit `empreinte.md` : kWh et kg CO2e par an par option et par
poste, g CO2e pour 1 000 requêtes, option la plus sobre et écarts, méthode
(Cloud Carbon Footprint) et sources. C'est une estimation de l'usage seul,
fabrication du matériel non comptée : écrivez-le tel quel dans l'offre.
