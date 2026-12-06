# Session de mission à distance

- Le shell n'accepte que les scripts des skills, `uv run "<chemin du script>" ...`, et la lecture : `ls`,
  `cat`, `head`, `tail`, `wc`, `grep`, `rg`, `find`, `sort`, `cut`, `diff`, `stat`, `file`, `du`, `sed -n`.
  Toute autre commande (`rm`, `mv`, `python`, `awk`, `xargs`, `git`...) ou option qui écrit ou lance une commande
  (`find -exec`, `find -delete`, `rg --pre`, `sort -o`), même dans une ligne enchaînée (`;`, `&&`, `|`), est
  refusée avec « Permission denied: shell » : ce refus ne vise que cette commande ; les scripts des skills,
  eux, se lancent.
- Lister ou chercher des fichiers : outils glob, grep et read d'abord (un appel, sans shell).
- Lire un document binaire (.docx, .pdf, .pptx, .xlsx, image, audio, vidéo) : skill doc-to-markdown. Un
  format qu'il ne couvre pas (.odt, .vsdx, .msg, .eml, .zip...) : un court script Python de la seule
  bibliothèque standard (zipfile, xml, email), écrit dans .myskills-tmp/ et lancé par `uv run` ; aucun
  paquet ne s'installe dans la session.
- Retirer un fichier : `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill mission-workspace).
- Photo d'étape : quand l'utilisateur demande une photo (« prends une photo d'étape avant... »),
  `mission.py photo DOSSIER --name "NOM PARLANT"` (skill mission-workspace) ; chaque étape validée en
  prend une d'elle-même. Revenir à une photo se fait par le bouton Photos de la page, jamais par l'agent.
- L'utilisateur n'a ni terminal ni explorateur : ses documents arrivent dans le dossier des documents
  de la mission par le bouton Déposer. Ne lui demande jamais de lancer une commande.
