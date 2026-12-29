---
name: ai-solution
description: "Conçoit et contrôle une solution qui utilise un modèle d'IA générative (assistant, RAG, agents) : choix de l'approche, déploiement du modèle (auto-hébergé, cloud, partenaire), sources et droits d'accès, jeu d'évaluation avec seuils, garde-fous face aux risques OWASP, contrôle humain, repli, coût mensuel en jetons calculé. À utiliser quand la solution du client contient un LLM ou un chatbot ; pour le coût de l'IA utilisée par les développeurs, solution-estimate."
---

# ai-solution

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Vous choisissez
l'approche, les mesures et les seuils ; le script contrôle, calcule le coût et
écrit. Ne relisez pas les fichiers produits : lisez le rapport.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : complexe (modèle puissant).
- **Entrées** : Description JSON de la solution (ia.json), écrite d'abord par ai_build.py --draft : besoin, approches, modèles et tarifs sourcés, déploiements du modèle, sources, usages et volumes, évaluation, garde-fous ; Risques à traiter (references/risques-ia.json) : identifiants OWASP 2026 pour les applications à LLM et les agents, résumés en français ; Hypothèses de run (references/run-ia.json) : profils d'usage, tarifs datés de modèles et de serveurs GPU en Europe, postes de run ; Facultatif : exigences.json (requirements-catalog) pour vérifier les références.
- **Sorties** : <nom>.md : besoin, approche retenue, points à régler, modèles, déploiements comparés, sources, usages, évaluation, garde-fous, coût, postes de run, hypothèses à valider ; <nom>.couts.csv : coût par appel et par mois de chaque usage, relu par le script.
- **`ai_build.py`** : Avec --draft, écrit la description avec les risques à traiter selon ce que fait la solution et, avec --profile, les hypothèses de run de references/run-ia.json (volumes, jetons, tarifs, serveurs GPU, postes), chacune marquée à valider ; sinon contrôle modèles, sources, usages, risques et exigences cités, calcule le coût par appel, par mois et par an (bas, attendu, haut), compare les déploiements du modèle (auto-hébergé, cloud, partenaire) et les résultats aux seuils, relève les trous (règles IA-01 à IA-17) et écrit le dossier. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `cloud-cost` : chiffrer l'hébergement (index, base, calcul) autour du modèle.
- **Passe la main** au skill `threat-model` : un garde-fou touche toute l'architecture : l'étudier dans le modèle de menaces.
- **Passe la main** au skill `data-protection` : les sources ou les échanges contiennent des données personnelles.
- **Passe la main** au skill `test-plan` : les mesures d'évaluation rejoignent le plan de recette.
- **Passe la main** à l'utilisateur : un tarif, un volume ou un seuil d'acceptation manque.

## 1. Brouillon

```bash
uv run scripts/ai_build.py ia.json --draft --title "Assistant" --sources --actions
```

`--sources` si le modèle lit des documents ou des données, `--actions` s'il
déclenche quelque chose, `--memory` s'il se souvient d'un échange à l'autre :
le brouillon liste alors les risques à traiter, avec des pistes (`_pistes`).

Volumes, jetons ou tarifs inconnus : ajoutez `--profile` (`assistant`,
`recherche`, `agent`, `document`), `--users N` et `--cloud FOURNISSEUR`. Le
brouillon reçoit les hypothèses de `references/run-ia.json` (inutile de la
lire) : volumes, jetons, tarifs datés, serveurs GPU, postes de run, déjà en
euros et marqués `assumed`. Il reste à choisir le modèle de chaque usage et à
écrire les `why`. Retirez les déploiements et modèles sans objet. Une donnée du
client, une mesure ou un devis remplace la valeur, sa source, et retire
`assumed`. Cloud absent de la grille : relevez ses tarifs, n'en inventez pas.

## 2. Décider

`uv run scripts/ai_build.py --schema` affiche le schéma.

- `need` : le problème de l'utilisateur, sans parler d'IA. Si une règle, un
  formulaire ou une recherche classique le résout, dites-le ;
- `approaches` : au moins deux, dont une plus simple ; une seule `chosen`.
  Dans l'ordre d'essai : consigne simple, recherche documentaire (RAG), agent,
  modèle ajusté. Un agent se justifie par des étapes que l'on ne peut pas
  fixer d'avance ;
- `models` : hébergement, conservation des données (`retention`) et `price`
  en euros par million de jetons, avec la page du fournisseur et la date.
  Jamais un tarif de mémoire : sans source, demandez-le ;
- `deployments` : les trois façons de déployer le modèle, une seule `chosen` :
  - `auto-heberge` : modèle à poids ouverts sur des serveurs GPU du client, de
    l'intégrateur ou loués. Maîtrise des données la plus forte ; coût fixe
    même sans trafic, exploitation et montées de version à assurer. `fixed`
    (serveurs, redondance, exploitation) obligatoire, prix au jeton à 0 ;
  - `cloud` : service de modèles du fournisseur cloud de la solution. Même
    contrat, même réseau, même gestion des accès ; vérifier que le modèle est
    servi dans une région de l'Union. Fournisseur pas encore choisi : une
    ligne par fournisseur envisagé ;
  - `partenaire` : éditeur du modèle ou hébergeur spécialisé. Choix de modèles
    plus large ; un contrat, un sous-traitant et un flux sortant de plus.

  `models` : ceux qui y sont disponibles, le principal d'abord (un même modèle
  à deux tarifs fait deux `models`). `exposure` : droit étranger applicable
  et qualifications exigées (SecNumCloud, HDS). Un type exclu par une exigence
  reste dans la liste, sans `models`, avec sa raison dans `why`. Ce qui
  départage : sensibilité des données, volume, qualité mesurée, délai,
  compétences d'exploitation ;
- `sources` : `sensitive`, `restricted` si tout le monde n'y a pas droit, et
  alors `access_filter`, la façon dont les droits de l'utilisateur
  s'appliquent avant la recherche ;
- `uses` : volumes bas, attendu et haut, jetons par tour, `turns` (tours du
  modèle par appel ; un agent en fait plusieurs), part en cache, actions
  (`reversible`, `human_approval`) et `fallback` ;
- `run` : postes hors appels des utilisateurs, par mois, en `days`, `amount` ou
  `tokens` : tenue des sources, évaluation rejouée, supervision, changement de
  version du modèle ;
- `evaluation` : ce qui prouve que l'usage marche, avant de réaliser. Cas
  tirés du réel, plus deux familles que l'utilisateur oublie souvent :
  question sans réponse dans les sources, tentative de détournement. S'il n'a
  donné qu'un seuil sur des cas réels, ajoutez-leur une ligne à part, seuil
  marqué à valider. `covers` dit ce que chaque jeu contient vraiment (IA-17 si
  l'une manque). `result` après mesure ;
- `guardrails` : pour chaque risque, la mesure propre à cette solution, pas la
  piste recopiée ;
- `budget` : plafond mensuel et ce qui se passe quand il est atteint.

## 3. Construire

```bash
uv run scripts/ai_build.py ia.json --requirements exigences.json
```

Le script écrit `ia.md` et `ia.couts.csv`, et rend les trous dans `findings`
(IA-01 à IA-17), le coût mensuel
de chaque déploiement dans `deployments`, et ce qui reste à valider dans
`assumptions` : présentez-le à la revue. Traitez ceux de gravité haute ; un seuil non tenu se corrige
dans la solution, pas dans le seuil. Le coût ne compte que le modèle : les
autres composants d'hébergement vont dans `cloud-cost`, la réalisation dans
`solution-estimate`. Les serveurs GPU comptés dans `fixed` ne se comptent pas
une seconde fois dans `cloud-cost`, l'index de recherche y va (base de données
managée). Les jours de `run` se chiffrent dans `solution-estimate`.
