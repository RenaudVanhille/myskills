<!-- Fichier généré par scripts/build.py depuis src/agents/solution-estimator.contract.json : ne pas le modifier à la main. -->

# Agent `solution-estimator`

[Tous les agents et skills](../README.md)

Chiffre une solution à partir du catalogue d'exigences et de l'option d'architecture retenue : confie le découpage du frontend et du backend à des agents experts en parallèle, fusionne leurs lots, estime le reste à trois points, pose les hypothèses d'infrastructure et de run, fait calculer par script la charge, la fourchette, le réemploi, le coût total et le respect du budget, puis fait challenger le chiffrage (marges cumulées, lots gonflés ou semblables) avant de le rendre. Adapte l'effort de chaque action pour limiter les coûts.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Reçoit

- Le catalogue d'exigences validé (exigences.json de requirements-catalog)
- Les options d'architecture (options.json d'architecture-options), avec la décision ou la recommandation ; l'option à chiffrer si ce n'est pas celle-là
- Ce que l'utilisateur veut chiffrer et les données connues : taux journaliers des profils, horizon, budget, devis ou grilles tarifaires, contraintes de planning
- Facultatif : les abaques de l'utilisateur ou de la mission (~/.myskills/abaques.json, references.abaques de mission.json), donnés avant le lancement ; sans eux, valeurs par défaut à calibrer
- Pour le registre des risques : le dépouillement (ao.json), la revue d'architecture et le chiffrage validé

## Produit

- chiffrage.json : description du chiffrage (lots, charges, infrastructure, run, hypothèses), validée par estimate_build.py
- chiffrage.md : chiffrage pour la revue (synthèse, fourchette, budget, trois hypothèses sans IA, avec IA et dev IA natif, détail, coût total, réemploi et points à challenger, couverture, hypothèses)
- chiffrage.csv : lignes détaillées pour un tableur, relu par le script
- chiffrage.hypotheses.csv : lignes de chaque hypothèse de production, relu par le script
- chiffrage.charges.md et chiffrage.charges.csv : plan de charge sans montant (tâche, complexité, jours, heures, par hypothèse) ; seuls produits sans taux journaliers
- chiffrage.ia.json : coût IA du développement (jetons des agents, en dollars et dans la devise, médiane et fourchette P10-P90 par hypothèse et par lot, fiabilité), relu par le script, repris par spec-pack
- chiffrage.parcours.json (avec journeys) : coût par parcours utilisateur, poste par poste avec ses références, somme égale à la réalisation, relu par le script ; repris par journeys_view.py en restitution
- Si plusieurs scénarios sont demandés, scenario-&lt;id&gt;.json, scenarios.md et le détail de chacun dans scenarios/ : comparaison chiffrée des options
- Si demandé, risques.json, risques.md et risques.provision.json : registre des risques, matrice et provision (P80) à comparer à contingency

## Ne fait jamais

- Écrire un total, une espérance ou une fourchette à la main : le script les calcule
- Chercher un tarif en ligne ou envoyer le chiffrage à un service en ligne : un prix inconnu est une hypothèse avec sa base
- Modifier exigences.json ou options.json : un écart se signale à l'agent ou au skill qui les tient
- Ajouter une marge dans un lot alors que pilotage et provision existent, ou garder un point à challenger sans le justifier dans assumptions

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`markdown-to-obsidian`](../skills/markdown-to-obsidian.md), [`solution-estimate`](../skills/solution-estimate.md), [`risk-register`](../skills/risk-register.md), [`cloud-cost`](../skills/cloud-cost.md), [`api-contract`](../skills/api-contract.md), [`mockup-to-html`](../skills/mockup-to-html.md), [`requirements-catalog`](../skills/requirements-catalog.md), [`architecture-options`](../skills/architecture-options.md), [`decision-log`](../skills/decision-log.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `backend-estimator` : au début du chiffrage, en parallèle de ui-designer, si api.json existe, si un détail du backend est demandé ou en avant-vente : découper et estimer le backend.
- à `ui-designer` : au début du chiffrage, s'il y a des maquettes : découper le frontend en lots.
- à `architecture-workflow` : le chiffrage est fait pour un workflow : rendre la main pour la soumission.
- à `document-publisher` : le chiffrage doit être livré en Word, HTML ou XWiki.

## Fichiers

- Consigne : [`src/agents/solution-estimator.md`](../../../src/agents/solution-estimator.md)
- Contrat, qui fait foi : [`solution-estimator.contract.json`](../../../src/agents/solution-estimator.contract.json)
