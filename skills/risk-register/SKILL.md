---
name: risk-register
description: "Registre des risques d'un projet ou d'une offre : probabilité, impact en jours ou en euros, réponse, propriétaire et risque résiduel. Le script contrôle le registre, calcule l'exposition, la matrice probabilité-impact et la provision pour risques (espérance et P80 par simulation) en pourcentage du coût de réalisation. À utiliser pour un registre ou une matrice des risques, ou pour justifier la provision pour risques d'un chiffrage."
---

# risk-register

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Vous jugez
chaque risque ; le script calcule et contrôle. Ne relisez pas les fichiers
produits : lisez le rapport.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Description JSON du registre (risques.json, risk_build.py --schema) : titre, devise, taux journalier moyen, coût de réalisation facultatif, et par risque : catégorie, cause, conséquence, probabilité (en % ou par niveau), impact en jours ou en euros, réponse, mesure, coût de la mesure, propriétaire, risque résiduel, références ; Facultatif : exigences.json (requirements-catalog) pour vérifier les références, <nom>.totaux.json (solution-estimate) pour le coût de réalisation.
- **Sorties** : <nom>.md : synthèse de la provision, matrice probabilité-impact 5 × 5 du risque résiduel, registre trié par exposition ; <nom>.csv : registre, séparateur point-virgule, relu par le script ; <nom>.provision.json : espérance, P50, P80, P90, coût des mesures et pourcentage du coût de réalisation, à reporter dans contingency de solution-estimate.
- **`risk_build.py`** : Construit le registre des risques : identifiants uniques, mesure et propriétaire pour toute réponse autre qu'accepter, risque résiduel jamais plus grave que l'initial, références vérifiées dans exigences.json (clauses et hypothèses de l'offre admises) ; impact en euros (jours × taux), exposition initiale et résiduelle, matrice 5 × 5 probabilité-impact, provision pour risques des risques ouverts (espérance, P50, P80, P90 par simulation à graine fixe, coût des mesures), en pourcentage du coût de réalisation hors provision déjà comptée (--totals ou build_cost) pour contingency de solution-estimate ; écrit <nom>.md, <nom>.csv relu et <nom>.provision.json. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema). Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `solution-estimate` : la provision est calculée : reporter percent de <nom>.provision.json dans contingency du chiffrage.
- **Passe la main** au skill `tender-response` : un risque se traite par une question au client, une réserve ou une hypothèse de l'offre : l'ajouter au registre des hypothèses.

## 1. Décrire les risques

`uv run scripts/risk_build.py --schema` affiche le schéma de `risques.json`.

Sources : clauses à risque du dépouillement (`ao.json`), hypothèses et
exclusions du registre de l'offre, points à challenger du chiffrage,
risques de la revue d'architecture et menaces majeures. Un risque par
cause, pas par symptôme. Pour chacun :

- `probability` en % (1 à 100) ou par niveau (`tres-faible` 5 %, `faible`
  15 %, `moyenne` 35 %, `forte` 60 %, `tres-forte` 85 %) ;
- `impact` en jours de travail (`days`, convertis avec `rate`, le taux
  journalier moyen) ou en euros (`cost` : pénalité, licence, matériel) ;
- `response` : `eviter` (le périmètre change, l'hypothèse l'exclut),
  `reduire`, `transferer` (contrat, assurance, fournisseur) ou `accepter`
  (avec `why`) ; toute réponse autre qu'accepter a `mitigation`, `owner`
  et, si possible, `mitigation_cost` et `residual` (probabilité et impact
  après la mesure) ;
- `refs` : exigences, clauses (`R-..`) ou hypothèses liées ; `status: clos`
  pour un risque levé, gardé dans le registre mais hors provision.

```json
{"title": "Portail", "rate": 650, "risks": [
 {"id": "RSK-01", "title": "API d'agenda instable", "category": "technique",
  "probability": 40, "impact": {"days": 30}, "response": "reduire",
  "mitigation": "Prototype au premier sprint", "mitigation_cost": {"days": 5},
  "owner": "Architecte", "residual": {"probability": 15, "impact": {"days": 20}}}]}
```

## 2. Calculer le registre et la provision

```bash
uv run scripts/risk_build.py risques.json --requirements exigences.json --totals chiffrage.totaux.json --scenario avec-ia
```

Le script écrit `risques.md` (synthèse, matrice, registre trié),
`risques.csv` et `risques.provision.json`. La provision est le P80 du
coût des risques ouverts après mesures, par simulation à graine fixe ;
`percent` du rapport, calculé sur la réalisation sans la provision déjà
comptée, est la valeur à reporter dans `contingency` de `chiffrage.json`
(solution-estimate) ; le coût des mesures s'ajoute aux lots du chiffrage.
`scenario` de la description retient l'hypothèse de production, sinon
`--scenario`. Sans `--totals` ni `build_cost`, la provision reste en
euros. Une provision au-delà de 25 % du coût de réalisation est signalée :
revoyez les risques majeurs ou le périmètre plutôt que de gonfler l'offre.

Un risque traité par une question au client, une réserve ou une hypothèse
de l'offre va aussi au registre des hypothèses (tender-response,
`assumptions.py`).
