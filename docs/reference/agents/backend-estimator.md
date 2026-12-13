<!-- Fichier généré par scripts/build.py depuis src/agents/backend-estimator.contract.json : ne pas le modifier à la main. -->

# Agent `backend-estimator`

[Tous les agents et skills](../README.md)

Expert du chiffrage backend : à partir des exigences, de l'option d'architecture et des interfaces (api.json, OpenAPI, AsyncAPI), découpe le backend en lots à trois points par ressource, opération, événement et intégration, avec le réemploi entre fonctionnalités, et rend des lots traçables à l'orchestrateur du chiffrage. Abaques de l'utilisateur ou de la mission, sinon par défaut et signalés à calibrer. Adapte l'effort de chaque action pour limiter les coûts.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Reçoit

- Un message de passage de solution-estimator : le dossier du chiffrage, exigences.json et options.json, l'option à chiffrer
- Facultatif : la description des interfaces (api.json d'api-contract) ou ses contrats OpenAPI et AsyncAPI ; les abaques de l'utilisateur ou de la mission

## Produit

- api.json, s'il n'existait pas : description des interfaces, contrôlée par api_build.py (contrats OpenAPI et AsyncAPI écrits)
- decoupage-back.lots.json : lots backend à trois points au format de solution-estimate, avec le réemploi déclaré, repris par estimate_build.py --draft --lots
- decoupage-back.md : découpage backend pour la revue (lot, complexité, charge, réemploi, base)

## Ne fait jamais

- Écrire des lots ou des charges hors des scripts : on ajuste la complexité ou la charge d'un lot du découpage, avec sa raison dans note
- Chiffrer le frontend, l'infrastructure, le run, le pilotage ou la provision : ils reviennent à ui-designer et à solution-estimator
- Retirer un réemploi déduit sans dire ce qui diffère, ou en ajouter sans base
- Modifier exigences.json ou options.json : un écart se signale à solution-estimator

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`api-contract`](../skills/api-contract.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `solution-estimator` : les lots backend sont prêts : les fusionner dans le chiffrage.

## Fichiers

- Consigne : [`src/agents/backend-estimator.md`](../../../src/agents/backend-estimator.md)
- Contrat, qui fait foi : [`backend-estimator.contract.json`](../../../src/agents/backend-estimator.contract.json)
