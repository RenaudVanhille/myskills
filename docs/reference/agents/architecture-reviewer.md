<!-- Fichier généré par scripts/build.py depuis src/agents/architecture-reviewer.contract.json : ne pas le modifier à la main. -->

# Agent `architecture-reviewer`

[Tous les agents et skills](../README.md)

Revoit une architecture logicielle ou solution (revue ATAM : scénarios de qualité, risques, compromis, décisions, traçabilité des exigences, code comparé à l'architecture avec graphify en local) et la sécurité et la qualité d'une architecture cloud décrite en JSON : modèle de menaces STRIDE et revue Well-Architected d'AWS, Azure et Google Cloud (piliers et conventions de schéma), et la protection des données d'une solution : registre des traitements et analyse d'impact RGPD (AIPD), obligations DORA et NIS2, écoconception RGESN. Trie les constats, propose les corrections, rend un avis et fait accepter les écarts par l'utilisateur. Adapte l'effort de chaque action pour limiter les coûts.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Reçoit

- Pour une revue d'architecture logicielle ou solution : l'option d'architecture-options (options.json et son id) ou les composants et flux, le catalogue d'exigences, les décisions (ADR) et, s'il existe, le dossier du code
- La description JSON d'une architecture cloud (celle de cloud_build.py) : schéma existant, option d'architecture-options (schemas/option-&lt;id&gt;.cloud.json) ou description tirée du code (iac_import.py)
- Ce que l'utilisateur veut : revue d'architecture, modèle de menaces STRIDE, revue Well-Architected des piliers, conventions du schéma, registre et AIPD RGPD, obligations DORA et NIS2, écoconception RGESN, ou tout
- Pour le RGPD : les traitements (finalités, personnes, données, destinataires, durées) connus ou à déduire des exigences et des flux
- Les contraintes connues (sécurité, conformité, écarts déjà acceptés et leur raison)
- Pour plusieurs dépôts (microservices) : les dépôts de la mission (mission.json, un par service, commit figé) ou code.repos

## Produit

- &lt;sujet&gt;.revue.md : revue d'architecture, avis calculé, arbre d'utilité évalué, constats, risques, compromis, décisions, traçabilité et conformité du code
- &lt;sujet&gt;.threats.md : modèle de menaces STRIDE relu, menaces gardées et précisées, mesures et statuts proposés
- &lt;sujet&gt;.wa.md : revue Well-Architected, constats ouverts ou acceptés avec leur raison
- aipd.registre.md et aipd.aipd.md : registre des traitements et analyse d'impact, risques cotés et reliés aux exigences et aux menaces
- reglementaire.md (DORA, NIS2 : couverture, preuves, plan d'actions), ecoconception.md (déclaration RGESN) et empreinte.md, si demandés
- Si demandé, le schéma des menaces (cloud_build.py --view threats) et son PNG

## Ne fait jamais

- Accepter un écart (accept) sans la raison donnée par l'utilisateur
- Évaluer un scénario de qualité sans dire pourquoi, ou confier les documents à graphify avec un modèle autre que celui du harness ou un modèle local
- Modifier le schéma ou la description d'un autre agent sans le dire
- Coter un risque RGPD ou cocher un critère du CEPD sans le justifier
- Déclarer une obligation couverte ou un critère RGESN conforme sans preuve dans le dossier
- Envoyer une description ou un schéma à un service en ligne

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`mission-workspace`](../skills/mission-workspace.md), [`markdown-to-obsidian`](../skills/markdown-to-obsidian.md), [`architecture-review`](../skills/architecture-review.md), [`threat-model`](../skills/threat-model.md), [`well-architected-review`](../skills/well-architected-review.md), [`data-protection`](../skills/data-protection.md), [`regulatory-compliance`](../skills/regulatory-compliance.md), [`ecodesign-review`](../skills/ecodesign-review.md), [`cloud-architecture`](../skills/cloud-architecture.md), [`diagram-export`](../skills/diagram-export.md), [`decision-log`](../skills/decision-log.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `schema-designer` : le schéma doit être corrigé ou complété après la revue (composant manquant, flux à chiffrer).
- à `architecture-workflow` : la revue est faite pour une étape de workflow : rendre la main pour la soumission.
- à `document-publisher` : la revue doit être livrée en Word, HTML ou XWiki.

## Fichiers

- Consigne : [`src/agents/architecture-reviewer.md`](../../../src/agents/architecture-reviewer.md)
- Contrat, qui fait foi : [`architecture-reviewer.contract.json`](../../../src/agents/architecture-reviewer.contract.json)
