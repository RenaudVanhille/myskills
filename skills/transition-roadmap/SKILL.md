---
name: transition-roadmap
description: "Construit la feuille de route de transition d'une architecture actuelle vers la cible : chantiers et jalons, vagues de migration reprises de migration-assessment, dates, marges et chemin critique calculés par script, échéance contrôlée, Gantt Mermaid et CSV. Écrit aussi le plan de conduite du changement : publics, formations et leur charge, communications, accompagnement. À utiliser pour un plan de transition, une trajectoire, un planning de migration, un schéma directeur à phaser, ou un plan de formation des utilisateurs."
---

# transition-roadmap

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Vous
découpez la transition en chantiers et estimez leur durée ; le script
calcule les dates, les marges et le chemin critique.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Description JSON des chantiers et jalons de la transition (roadmap_build.py --schema) ; Facultatif : les vagues de migration (<nom>.waves.json de migration-assessment) ; Facultatif : un chiffrage de solution-estimate (<nom>.phases.json ou <nom>.charges.csv) pour le brouillon du planning de réalisation (--draft --estimate) ; Pour la conduite du changement : description JSON des publics, formations et communications (change_build.py --schema).
- **Sorties** : <nom>.md : synthèse (dates, durée, chemin critique), tableau des chantiers avec marges, diagramme de Gantt Mermaid ; <nom>.csv : une ligne par chantier (dates, durée, lot, responsable, critique) ; <changement>.md : plan de conduite du changement (publics, formations et charge, calendrier, accompagnement, points à régler) ; <changement>.csv : calendrier, relu.
- **`roadmap_build.py`** : Reprend les vagues de migration comme chantiers, contrôle les prédécesseurs (connus, sans cycle), calcule les dates au plus tôt, les marges, le chemin critique et la fin du programme, signale l'échéance dépassée et les chantiers trop longs, écrit le tableau et le diagramme de Gantt Mermaid. Avec --draft --estimate : planning de réalisation tiré d'un chiffrage (solution-estimate) : un chantier par phase de livraison suivi de son jalon de mise en service (date cible en échéance), sinon un chantier par activité du plan de charge ; durées = jours / (équipe x 5), à relire ; échéance propre (due) d'un chantier contrôlée. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **`change_build.py`** : Contrôle les publics cités et les dates, calcule sessions, jours de formateur et jours passés en formation, vérifie que les formations tiennent avant la mise en service, relève les trous (règles CHG-01 à CHG-08 : public touché sans formation, message ou relais, rien après la mise en service, adoption non mesurée) et écrit le plan de conduite du changement. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `migration-assessment` : les vagues de migration ne sont pas encore calculées.
- **Passe la main** au skill `solution-estimate` : les jours de formateur de la conduite du changement doivent entrer dans le chiffrage.
- **Passe la main** au skill `diagram-export` : le diagramme de Gantt doit être rendu en image (export.py <nom>.md).
- **Passe la main** à l'agent `document-publisher` : la feuille de route doit être livrée en Word, PowerPoint ou HTML.
- **Passe la main** à l'utilisateur : arbitrer une échéance dépassée : raccourcir le chemin critique, ajouter des moyens ou décaler.

## 1. Décrire

Fichier `feuille-de-route.json` (`uv run scripts/roadmap_build.py --schema`
donne sa forme sur une ligne) : `title`, `start` (début du programme),
`deadline` si une échéance est imposée, et :

- `waves` : les vagues de `migration-assessment` (`file` :
  `migration.waves.json`), chacune devient un chantier `V1`, `V2`... après
  la précédente ; `weeks` donne les semaines par effort (défaut S 2, M 4,
  L 8, XL 16) et `after` les chantiers à finir avant la première vague ;
- `items` : les autres chantiers (socle, sécurité, conduite du changement,
  décommissionnement) et les jalons (`weeks: 0`), avec `after` (chantiers
  ou vagues), `lot`, `owner`, et `start` seulement pour une date imposée.

Un chantier de plus de 26 semaines se découpe. Une durée sans source
(atelier, chiffrage) est une hypothèse : dites-la à l'utilisateur.

## 2. Calculer

```bash
uv run scripts/roadmap_build.py feuille-de-route.json
```

Corrigez jusqu'à zéro erreur (prédécesseur inconnu ou en cycle). Le
rapport donne les dates, la durée, le chemin critique et `late_weeks` ;
une échéance dépassée se présente à l'utilisateur avec le chemin critique
à raccourcir. Ne relisez pas `feuille-de-route.md` : le diagramme de Gantt
Mermaid y est écrit par le script ; pour une image, `diagram-export`
(`export.py feuille-de-route.md`) le rend en PNG.

## 3. Planning de réalisation d'un chiffrage

Après un chiffrage (`solution-estimate`), le brouillon se tire de lui :

```bash
uv run scripts/roadmap_build.py planning.json --draft --estimate chiffrage.json --team 4 [--scenario avec-ia] --start 2027-01-04
```

Avec des phases de livraison (`chiffrage.phases.json`) : un chantier par
phase, à la suite, et son jalon de mise en service dont l'échéance (`due`)
est la date cible de la phase. Sinon, un chantier par activité du plan de
charge (cadrage, conception, réalisation et intégration en parallèle,
tests, déploiement). Durée = jours de l'hypothèse / (ETP x 5). Demandez
l'équipe, l'hypothèse et la date de démarrage en une question ; relisez
durées et dépendances (activités parallèles qui se partagent l'équipe,
phases qui se chevauchent), ajoutez `deadline` si une fin est imposée, puis
calculez comme en 2. Le rapport donne `late_items`, les jalons en retard
sur leur date cible.

## 4. Conduite du changement

Décrivez dans `changement.json` (`change_build.py --schema`) la date de mise
en service, les publics (`size`, `impact`, `changes`, `relays`), les
formations (`hours`, `group_size`, `sessions_per_week`, `start`), les
communications, l'accompagnement (`support`), les mesures d'adoption et le
critère de report (`fallback`).

```bash
uv run scripts/change_build.py changement.json
```

Le script calcule sessions, jours de formateur et calendrier, et rend les
trous dans `findings` (CHG-01 à CHG-08). `trainer_days`, préparation
comprise, est la charge à reprendre dans le chiffrage. Un effectif absent
des sources se demande : il change le nombre de sessions.
