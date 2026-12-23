<!-- Fichier généré par scripts/build.py depuis skills/ai-solution/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `ai-solution`

[Tous les agents et skills](../README.md)

Conçoit et contrôle une solution qui utilise un modèle d'IA générative (assistant, RAG, agents) : choix de l'approche, déploiement du modèle (auto-hébergé, cloud, partenaire), sources et droits d'accès, jeu d'évaluation avec seuils, garde-fous face aux risques OWASP, contrôle humain, repli, coût mensuel en jetons calculé. À utiliser quand la solution du client contient un LLM ou un chatbot ; pour le coût de l'IA utilisée par les développeurs, solution-estimate.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Description JSON de la solution (ia.json), écrite d'abord par ai_build.py --draft : besoin, approches, modèles et tarifs sourcés, déploiements du modèle, sources, usages et volumes, évaluation, garde-fous
- Risques à traiter (references/risques-ia.json) : identifiants OWASP 2026 pour les applications à LLM et les agents, résumés en français
- Hypothèses de run (references/run-ia.json) : profils d'usage, tarifs datés de modèles et de serveurs GPU en Europe, postes de run
- Facultatif : exigences.json (requirements-catalog) pour vérifier les références

## Sorties

- &lt;nom&gt;.md : besoin, approche retenue, points à régler, modèles, déploiements comparés, sources, usages, évaluation, garde-fous, coût, postes de run, hypothèses à valider
- &lt;nom&gt;.couts.csv : coût par appel et par mois de chaque usage, relu par le script

## Scripts

### `ai_build.py`

Avec --draft, écrit la description avec les risques à traiter selon ce que fait la solution et, avec --profile, les hypothèses de run de references/run-ia.json (volumes, jetons, tarifs, serveurs GPU, postes), chacune marquée à valider ; sinon contrôle modèles, sources, usages, risques et exigences cités, calcule le coût par appel, par mois et par an (bas, attendu, haut), compare les déploiements du modèle (auto-hébergé, cloud, partenaire) et les résultats aux seuils, relève les trous (règles IA-01 à IA-16) et écrit le dossier.

```text
uv run scripts/ai_build.py ia.json --draft [--profile assistant|recherche|agent|document] [--users N] [--cloud FOURNISSEUR] [--actions] [--sources] [--memory] [--title TITRE] | ia.json [--requirements exigences.json] [--out-dir DOSSIER] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `ia.json` | description de la solution |
| `--draft` | écrit le brouillon, jamais par-dessus un fichier existant |
| `--actions` | avec --draft : le modèle déclenche des actions |
| `--sources` | avec --draft : le modèle lit des documents ou des données |
| `--memory` | avec --draft : le modèle garde une mémoire entre les échanges |
| `--profile` | avec --draft : hypothèses de run de la grille pour ce profil d'usage |
| `--users` | avec --profile : utilisateurs actifs par mois (défaut : 100, signalé) |
| `--cloud` | avec --profile : cloud de la solution, répétable (défaut : ceux de la grille) |
| `--title` | avec --draft : titre de la solution |
| `--requirements` | exigences.json : exigences citées vérifiées |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--strict` | code 1 dès un constat de gravité haute (le dossier est écrit quand même) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 brouillon ou dossier écrit, trous rendus dans findings ; tarif ancien ou plafond dépassé en avertissement ; 1 description invalide ou incomplète, référence inconnue : aucun fichier produit ; ou constat de gravité haute avec --strict.

## Liens avec les autres skills et agents

- Passe la main à [`cloud-cost`](cloud-cost.md) : chiffrer l'hébergement (index, base, calcul) autour du modèle.
- Passe la main à [`threat-model`](threat-model.md) : un garde-fou touche toute l'architecture : l'étudier dans le modèle de menaces.
- Passe la main à [`data-protection`](data-protection.md) : les sources ou les échanges contiennent des données personnelles.
- Passe la main à [`test-plan`](test-plan.md) : les mesures d'évaluation rejoignent le plan de recette.
- Passe la main à `utilisateur` : un tarif, un volume ou un seuil d'acceptation manque.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **ai-solution** : Solution à base d'IA : brouillon avec les risques à traiter, jamais réécrit ni construit tel quel ; coût calculé, déploiements du modèle et seuils comparés ; trous relevés et --strict ; références inconnues et description invalide refusées sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/ai-solution/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/ai-solution/contract.json)
