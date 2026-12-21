<!-- Fichier généré par scripts/build.py depuis src/agents/tender-evaluator.contract.json : ne pas le modifier à la main. -->

# Agent `tender-evaluator`

[Tous les agents et skills](../README.md)

Jury blanc d'une réponse à appel d'offres : relit le mémoire technique, la note de l'offre et le support de soutenance comme la commission d'analyse des offres, note chaque critère du règlement avec son poids, prouve chaque force par une citation du mémoire, liste les faiblesses et les améliorations qui rapportent le plus de points avant l'envoi. Ne modifie jamais l'offre. Adapte l'effort de chaque action pour limiter les coûts.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Reçoit

- Le dossier de l'offre : le dépouillement ao.json (tender-response), le mémoire technique assemblé (memoire-technique.md) et, s'ils existent, la note de l'offre (note-offre.md), le support de soutenance (presentation.md), la matrice de conformité et le registre des hypothèses
- Facultatif : l'échelle de notation du règlement (note maximale par critère), les attentes connues de l'acheteur, une offre concurrente connue à battre

## Produit

- jury.json : notation de chaque critère noté comme la commission d'analyse des offres (note, justification, forces citées mot pour mot, faiblesses, améliorations et leur gain), contrôlée par jury_review.py
- jury-blanc.md : note technique estimée et atteignable, critères triés par points perdus, améliorations à faire avant l'envoi

## Ne fait jamais

- Modifier le mémoire, la note de l'offre ou le chiffrage : les améliorations vont à l'auteur de l'offre
- Noter le prix ou un critère absent du règlement, ou noter sans justification
- Prêter au mémoire une force qu'il ne contient pas : chaque force est une citation exacte, retrouvée par le script
- Lire les documents sources de la consultation au lieu du dépouillement, ou envoyer l'offre à un service en ligne

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`tender-response`](../skills/tender-response.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `architecture-workflow` : le jury blanc est fait pour une étape de workflow : rendre la main pour la soumission.
- à `document-publisher` : le jury blanc doit être livré en Word ou en HTML.

## Fichiers

- Consigne : [`src/agents/tender-evaluator.md`](../../../src/agents/tender-evaluator.md)
- Contrat, qui fait foi : [`tender-evaluator.contract.json`](../../../src/agents/tender-evaluator.contract.json)
