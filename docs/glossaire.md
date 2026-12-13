# Glossaire

Les mots maison de myskills, par ordre alphabétique.

| Mot | Sens |
| --- | --- |
| ADR | Architecture Decision Record : la décision d'architecture, ses options et sa raison, écrite à l'étape de décision |
| Agent | Un rôle confié au modèle (orientation, moteur de workflow, extraction...) : il orchestre et valide, les skills font le travail. Voir [Agents et skills](utiliser/agents-et-skills.md) |
| Contrat | Le `contract.json` d'un skill ou d'un agent : entrées, sorties, scripts, options, schémas des rapports. Il fait foi |
| Couche | Une méthode proposée dans les missions à distance (myskills, BMAD...) : ce que contient la session de l'utilisateur |
| Étape facultative | Une étape d'un workflow que l'agent propose et que vous décidez de mener ou de sauter |
| Hub | Le site des missions à distance : connexion par GitLab, catalogue, création et ouverture des sessions |
| Journal | `journal.md` et `workflow.json` : l'état d'un workflow, ses décisions (`D-001`...) et ses événements (`E-001`...) |
| Mission | Un répertoire qui contient tout ce qui concerne une affaire : documents, vault, workflows, livrables. Voir [Mener une mission](utiliser/missions.md) |
| Nature | Le type d'une mission (avant-vente, revue, cadrage...) ; elle choisit le workflow démarré |
| Niveau | simple, moyen ou complexe : la difficulté d'une action, qui choisit le modèle. Voir [Modèles et coûts](utiliser/modeles-et-couts.md) |
| Ontologie | La liste des types de notes du vault, de leurs propriétés et de leurs relations ; toute note écrite par un script la respecte |
| Passage de main | Le message JSON qu'un agent envoie à un autre, validé avant l'envoi |
| Photo d'étape | Un état nommé de toute la mission, pour y revenir en cas de problème (`mission.py photo`) |
| Porte | Dans une session à distance, le service qui garde l'entrée de la session, son historique et ses fichiers |
| Porte de revue | La fin d'une étape : vous validez ou faites un retour avant que la suite démarre |
| POS | Plan d'occupation des sols du SI : la carte des zones, quartiers, îlots et applications d'un système d'information |
| Rapport | Le court JSON qu'un script écrit en sortie (`errors`, `warnings`, compteurs) ; l'agent le lit au lieu de relire les fichiers |
| Relais de sortie | Dans les missions à distance, le seul chemin vers internet : il ne laisse passer que les domaines autorisés |
| Skill | Un savoir-faire outillé (`skills/<nom>/`) : une consigne `SKILL.md` et des scripts qui font le travail mécanique |
| Socle | Dans les missions à distance, ce qu'on installe une fois sur le cluster (Traefik, cert-manager) |
| Vault | Le dossier Obsidian d'une mission, mémoire partagée entre les étapes, les agents et vous. Voir [Le vault Obsidian](utiliser/vault-obsidian.md) |
| Workflow | Une suite d'étapes à portes de revue, décrite en JSON. Voir [les workflows](workflows/README.md) |
| Zone | Un groupe d'étapes d'un workflow : lecture, cadrage, solutioning, chiffrage, restitution |
