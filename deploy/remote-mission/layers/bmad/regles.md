# Session de mission à distance, méthode BMAD

- Le shell n'accepte que `uv run "<chemin du script>" ...` (scripts des skills BMAD) et la lecture : `ls`,
  `cat`, `head`, `tail`, `wc`. Toute autre commande (`git`, `npx`, `node`, `python`, `rm`, `mv`...), ou une
  ligne qui en enchaîne une (`;`, `&&`, `|`), est refusée avec « Permission denied: shell » : ce refus ne
  vise que cette commande.
- Session des phases amont : idéation, analyse, PRD, UX, architecture, découpage en epics et stories.
  L'implémentation (développement, revue de code, tests, rétrospective) n'est pas installée ici ; si
  l'utilisateur la demande, dis-le-lui au lieu de l'improviser.
- Pas de git dans la session : l'historique est tenu par la session elle-même.
- Pas de réseau ni d'installation : `npx skills`, `bmad update` et toute mise à jour sont impossibles.
- Lister ou chercher des fichiers : outils glob, grep et read de préférence.
- Livrables dans `_bmad-output/` ; documents d'entrée dans `documents/`.
- L'utilisateur n'a ni terminal ni explorateur : ses documents arrivent dans `documents/` par le bouton
  Déposer. Ne lui demande jamais de lancer une commande.
