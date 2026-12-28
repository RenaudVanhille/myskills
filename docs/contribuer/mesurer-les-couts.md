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

## Comparer les modèles par niveau

`tests/benchmark.py` dit quel modèle suffit à chaque niveau de travail
(simple, moyen, complexe) : 6 cas par niveau, 3 essais par modèle, deux
ou trois modèles par niveau ([`tests/benchmark.json`](../../tests/benchmark.json)).
Tout l'essai, sous-agents compris, passe par le modèle essayé.

```bash
uv run tests/benchmark.py                      # plan et coût estimé, rien n'est lancé
uv run tests/benchmark.py run --max-usd 25     # lance, sans dépasser ce montant
uv run tests/benchmark.py report               # qualité, coût, durée et conclusion par niveau
```

Avec `run --keep DOSSIER`, les livrables restent : un fait mal écrit se
corrige, puis `rescore --keep DOSSIER` refait les notes sans rien relancer.

La qualité est la part de faits vérifiés sans modèle
([`tests/bench_facts.py`](../../tests/bench_facts.py)) : pièges posés dans
les documents, données à ne pas inventer, points à signaler. Les contrôles de
`cost.py` valent presque toujours 1 et ne séparaient pas deux modèles. Le
modèle le moins cher suffit si sa qualité moyenne est à moins de 0,03 du
meilleur, sans cas à plus de 0,15 de lui, et s'il ne répète pas une erreur (au
moins un essai sur deux) que le meilleur évite. Trois essais par cas donnent une
tendance, pas une preuve : relisez les faits manqués avant de changer
[`shared/models.json`](../../shared/models.json).

Résultat du 2026-12-27 (126 essais, 25 $), qualité moyenne et coût d'une passe
de 6 cas :

| Niveau | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Conclusion |
| --- | --- | --- | --- | --- |
| simple | 1,00 ; 0,07 $ | 0,96 ; 0,90 $ | - | Haiku suffit |
| moyen | 0,94 ; 0,07 $ | 0,96 ; 0,85 $ | - | Sonnet gardé |
| complexe | 0,94 ; 0,14 $ | 0,98 ; 1,45 $ | 0,99 ; 4,36 $ | Opus gardé |

Les moyennes sont proches, mais Sonnet a noté trop d'obligations DORA et NIS2
« partiel » à ses 3 essais, ce qu'Opus n'a jamais fait ; au niveau moyen,
Haiku oublie souvent des points que Sonnet relève. Les modèles de
`shared/models.json` ne changent donc pas.

Limites : un cas est une seule tâche, pas un workflow entier, et la qualité de
la rédaction n'est pas notée. Des faits ont été corrigés après lecture des
livrables, quand la note était fausse, puis tous les essais renotés.

Le banc ne lance que Claude Code. Un modèle d'un autre fournisseur (GPT dans
Copilot ou OpenCode) demande son propre lanceur ; les faits, eux, resservent.
Les cas n'ont que des documents fictifs.
