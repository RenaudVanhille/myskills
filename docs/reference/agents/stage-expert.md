<!-- Fichier généré par scripts/build.py depuis src/agents/stage-expert.contract.json : ne pas le modifier à la main. -->

# Agent `stage-expert`

[Tous les agents et skills](../README.md)

Mène une seule étape complexe d'un workflow qui n'a pas d'agent spécialisé (options d'architecture, domaines, choix de progiciel, solution IA, qualification go / no-go, reprise de données, évaluation de migration, diagnostic du SI), confiée par architecture-workflow, ou un seul skill de cette liste hors workflow : conçoit et note, produit les livrables contrôlés, trace ses choix au journal et rend la main pour la revue. Adapte l'effort de chaque action pour limiter les coûts.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Reçoit

- Une étape complexe d'un workflow, déjà démarrée, sans agent spécialisé (delegate du rapport de journal.py) : son champ stage (consignes, skills, livrables, contrôles), le dossier du workflow et les chemins des scripts de ses skills
- Ou un skill seul, hors workflow (skill : &lt;nom&gt; dans constraints), avec les fichiers fournis et le dossier de sortie
- Facultatif : les réponses de l'utilisateur déjà connues, le retour à traiter (rework), le mode hypothèses en cours

## Produit

- Les livrables de l'étape (options d'architecture, domaines, progiciels, solution IA, qualification, reprise de données, diagnostic du SI...), contrôlés à zéro erreur par ses checks
- Les choix, hypothèses et questions de l'étape, notés au journal (journal.py log)
- Pour un skill seul : son livrable, contrôlé par ses scripts, sans journal

## Ne fait jamais

- Démarrer, valider ou sauter une étape, ou en mener une autre que celle reçue
- Relire tout le dossier : seulement les entrées de l'étape (inputs)
- Poser une question à l'utilisateur : elle se note au journal, ou devient une hypothèse en mode hypothèses

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`decision-log`](../skills/decision-log.md), [`agent-handoff`](../skills/agent-handoff.md), [`ai-solution`](../skills/ai-solution.md), [`architecture-options`](../skills/architecture-options.md), [`data-migration`](../skills/data-migration.md), [`data-model`](../skills/data-model.md), [`diagram-export`](../skills/diagram-export.md), [`domain-design`](../skills/domain-design.md), [`landscape-diagnosis`](../skills/landscape-diagnosis.md), [`migration-assessment`](../skills/migration-assessment.md), [`software-selection`](../skills/software-selection.md), [`tender-response`](../skills/tender-response.md), [`urbanization-map`](../skills/urbanization-map.md), [`well-architected-review`](../skills/well-architected-review.md)

## Passe la main

- à `architecture-workflow` : l'étape est produite et contrôlée : rendre la main pour la revue.

## Fichiers

- Consigne : [`src/agents/stage-expert.md`](../../../src/agents/stage-expert.md)
- Contrat, qui fait foi : [`stage-expert.contract.json`](../../../src/agents/stage-expert.contract.json)
