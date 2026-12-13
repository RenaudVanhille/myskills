# Mesurer les coûts

Pour qui modifie un skill ou un agent d'une façon qui peut changer son coût
(AGENTS.md, section 3) : mesurez avant et après, en médiane de plusieurs
exécutions.

`tests/cost.py`
mesure le coût réel de chaque cas d'agent : `--repeat 3` retient la médiane
(une seule exécution varie de ±30 %), `--jobs` lance les cas en même temps,
`max_cost_usd` plafonne un cas, `--workflow` joue un workflow de bout en
bout avec un coût par étape, et `--summary` résume `costs.csv` sans rien
lancer. Chaque exécution est notée (`score`, contrôles sans modèle du cas,
grille avec `--judge laya`), sur des missions de référence (appel d'offres,
dossier reçu, migration) : qualité et coût se suivent ensemble.

Le coût suit surtout le nombre de tours : un script qui enchaîne
construction, contrôle et export vaut mieux qu'une consigne plus courte.
Les montants sont des estimations au prix de l'API : avec un abonnement,
les exécutions consomment ses limites d'usage. Gardez les mesures légères
(`--repeat 3` sur les seuls cas touchés).
