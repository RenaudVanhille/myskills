<!-- Fichier généré par scripts/build.py depuis skills/transition-roadmap/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `transition-roadmap`

[Tous les agents et skills](../README.md)

Construit la feuille de route de transition d'une architecture actuelle vers la cible : chantiers et jalons, vagues de migration reprises de migration-assessment, dates, marges et chemin critique calculés par script, échéance contrôlée, Gantt Mermaid et CSV. Écrit aussi le plan de conduite du changement : publics, formations et leur charge, communications, accompagnement. À utiliser pour un plan de transition, une trajectoire, un planning de migration, un schéma directeur à phaser, ou un plan de formation des utilisateurs.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Description JSON des chantiers et jalons de la transition (roadmap_build.py --schema)
- Facultatif : les vagues de migration (&lt;nom&gt;.waves.json de migration-assessment)
- Facultatif : un chiffrage de solution-estimate (&lt;nom&gt;.phases.json ou &lt;nom&gt;.charges.csv) pour le brouillon du planning de réalisation (--draft --estimate)
- Pour la conduite du changement : description JSON des publics, formations et communications (change_build.py --schema)

## Sorties

- &lt;nom&gt;.md : synthèse (dates, durée, chemin critique), tableau des chantiers avec marges, diagramme de Gantt Mermaid
- &lt;nom&gt;.csv : une ligne par chantier (dates, durée, lot, responsable, critique)
- &lt;changement&gt;.md : plan de conduite du changement (publics, formations et charge, calendrier, accompagnement, points à régler) ; &lt;changement&gt;.csv : calendrier, relu

## Scripts

### `roadmap_build.py`

Reprend les vagues de migration comme chantiers, contrôle les prédécesseurs (connus, sans cycle), calcule les dates au plus tôt, les marges, le chemin critique et la fin du programme, signale l'échéance dépassée et les chantiers trop longs, écrit le tableau et le diagramme de Gantt Mermaid. Avec --draft --estimate : planning de réalisation tiré d'un chiffrage (solution-estimate) : un chantier par phase de livraison suivi de son jalon de mise en service (date cible en échéance), sinon un chantier par activité du plan de charge ; durées = jours / (équipe x 5), à relire ; échéance propre (due) d'un chantier contrôlée.

```text
uv run scripts/roadmap_build.py FEUILLE.json [--out-dir DOSSIER] | PLANNING.json --draft --estimate chiffrage.json [--team ETP] [--scenario sans-ia|avec-ia|ia-natif] [--start AAAA-MM-JJ] | --schema
```

| Option | Effet |
| --- | --- |
| `FEUILLE.json` | description des chantiers et jalons |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--draft` | écrit le brouillon de la description depuis un chiffrage (jamais par-dessus un fichier existant) |
| `--estimate` | avec --draft : chiffrage.json de solution-estimate ; lit &lt;nom&gt;.phases.json (un chantier et un jalon de mise en service par phase de livraison, date cible en échéance) sinon &lt;nom&gt;.charges.csv (un chantier par activité) |
| `--team` | avec --draft : équipe en ETP, 5 jours par semaine (défaut 4) ; durée = jours / (ETP x 5) |
| `--scenario` | avec --draft : hypothèse de production du chiffrage (défaut sans-ia) |
| `--start` | avec --draft : début du programme (défaut : lundi prochain, signalé) |

Codes de sortie : 0 feuille de route écrite (avertissements possibles : échéance dépassée, chantier à découper) ; 1 description invalide, prédécesseur inconnu ou en cycle, fichier des vagues illisible, aucun chantier ; aucun fichier produit.

### `change_build.py`

Contrôle les publics cités et les dates, calcule sessions, jours de formateur et jours passés en formation, vérifie que les formations tiennent avant la mise en service, relève les trous (règles CHG-01 à CHG-08 : public touché sans formation, message ou relais, rien après la mise en service, adoption non mesurée) et écrit le plan de conduite du changement.

```text
uv run scripts/change_build.py changement.json [--out-dir DOSSIER] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `changement.json` | description du changement |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--strict` | code 1 dès un constat de gravité haute (le plan est écrit quand même) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 plan écrit, trous rendus dans findings ; 1 description invalide, public inconnu ou date fausse : aucun fichier produit ; ou constat de gravité haute avec --strict.

## Liens avec les autres skills et agents

- Passe la main à [`migration-assessment`](migration-assessment.md) : les vagues de migration ne sont pas encore calculées.
- Passe la main à [`solution-estimate`](solution-estimate.md) : les jours de formateur de la conduite du changement doivent entrer dans le chiffrage.
- Passe la main à [`diagram-export`](diagram-export.md) : le diagramme de Gantt doit être rendu en image (export.py &lt;nom&gt;.md).
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : la feuille de route doit être livrée en Word, PowerPoint ou HTML.
- Passe la main à `utilisateur` : arbitrer une échéance dépassée : raccourcir le chemin critique, ajouter des moyens ou décaler.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **planning-chiffrage** : Planning de réalisation tiré d'un chiffrage : avec des phases de livraison, un chantier par phase à la suite et son jalon de mise en service avec la date cible en échéance (dépassée avec une équipe d'un ETP : late_items) ; sans phases, un chantier par activité du plan de charge (réalisation et intégration en parallèle) dans l'hypothèse choisie ; Gantt Mermaid ; échéance au plus tard le jour du début signalée ; brouillon qui écraserait un fichier, sans --estimate, hypothèse inconnue (valeurs permises), date mal formée refusés.
- **change-plan** : Conduite du changement : sessions, jours de formateur et calendrier calculés ; trous relevés (formation après la mise en service, public sans message), --strict ; public inconnu, date fausse et description invalide refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/transition-roadmap/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/transition-roadmap/contract.json)
