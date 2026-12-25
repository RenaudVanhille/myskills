# Travailler dans une mission

Avec l'agent, les fichiers, les photos d'étape, les livrables et GitLab. [Retour au guide](README.md).

## Travailler avec l'agent

L'espace de travail s'ouvre sur la conversation, à gauche, et sur le panneau des fichiers de la mission, à
droite. À la première entrée, l'agent fait de lui-même le point : sur une mission neuve, il démarre le
parcours choisi ; sur une mission existante, il dit où en est chaque parcours, ce qui attend une décision
et la prochaine action, sans rien lancer sans votre accord.

![Conversation de démarrage et panneau des fichiers](captures/14-session-demarrage.png)

Écrivez comme à un collègue. L'agent avance étape par étape et s'arrête à chaque fin d'étape pour vous
faire relire ses livrables.

- **Relire** (bouton en haut à droite, ou **Relire** sur l'accueil) ouvre les livrables de l'étape, avec deux
  boutons : **Valider l'étape** et **Demander une correction**. Vous pouvez aussi le dire à l'agent.

![Relire et valider une étape](captures/30-relire.png)

- **Valider** : le bouton, ou une phrase (« je valide les exigences »). L'étape passe à « validée », une photo
  de la mission est prise et l'agent propose la suite.
- **Corriger** : décrivez ce qui ne va pas (« ajoute une exigence sur l'accessibilité RGAA niveau AA »,
  « le chiffrage du lot 2 est trop optimiste ») ; l'agent reprend l'étape.
- **Sauter une étape facultative** : dites pourquoi (« pas d'appel d'offres formel, saute le dépouillement »).
- **Revenir sur une étape déjà validée** : l'agent ne reprend que les étapes touchées par le changement.

![Un échange avec l'agent, un livrable ouvert à droite](captures/15-session-echange.png)

Cliquez sur un fichier du panneau de droite pour le lire : Markdown, tableaux et schémas Mermaid sont mis
en forme. Le panneau se met à jour quand l'agent ou un dépôt ajoute un fichier.

Ce que l'espace ne permet pas, volontairement : modifier un fichier à la main, ouvrir un terminal, lancer
des commandes, laisser l'agent aller sur le web ou sortir de la mission. Ces protections gardent le contenu de la mission
dans l'espace et dans GitLab. Pour une retouche manuelle, modifiez le fichier dans GitLab ou sur votre
poste : votre session reprendra la modification au prochain envoi.

Quatre boutons sont ajoutés en haut à droite : **Relire**, **Photos**, **Déposer** et **Déconnecter**. Un
cinquième, **Recherche web**, apparaît si elle est ouverte pour la mission.

## Lire les fichiers de la mission

**Déposer** ouvre, dans un onglet à part, la page des fichiers de la mission, en lecture seule. Elle sert
aussi à relire confortablement : le journal, les livrables et les notes du vault Obsidian y sont mis en
forme (propriétés, encadrés, liens entre notes, images, schémas Mermaid, PDF).

Le **journal** (`journal.md`) dit à tout moment ce qui est à faire, par vous ou par l'agent, et l'état de
chaque étape avec ses fichiers.

![Journal de la mission](captures/16-fichiers-journal.png)

Le **vault** se parcourt comme dans Obsidian : notes liées entre elles, rétroliens sous chaque note,
encadrés « À faire maintenant ». Sous une note, **Autour de cette note** dessine à gauche les notes qui la
citent et à droite celles qu'elle cite ; un clic ouvre la note visée. La **carte** d'un parcours
(`Carte.canvas`) montre l'ensemble.

![Note du vault mise en forme](captures/17-fichiers-vault.png)

L'onglet **Notes**, à gauche (ou le bouton « Notes » de la conversation), range toutes les notes par type :
exigences, décisions, risques... Le champ du haut y cherche dans le texte des notes, accents et majuscules
ignorés ; une note doit contenir tous les mots.

![Recherche dans les notes](captures/31-notes.png)

**Graphe des notes** montre toutes les notes et leurs liens, comme dans Obsidian : molette pour zoomer, clic
pour ouvrir une note, types à afficher ou non (journal et suivi des étapes sont cachés au départ).

![Graphe des notes](captures/33-graphe-notes.png)

![Liens autour d'une note](captures/32-liens-note.png)

Les **tableaux** (`Tableaux.base`) listent les notes d'un parcours (exigences, décisions, risques...) avec
leurs propriétés, triées et filtrées.

![Tableau des exigences](captures/18-fichiers-tableaux.png)

## Déposer des documents

**Déposer des documents** (page des fichiers) ou le bouton **Déposer** de la session : glissez vos
fichiers ou choisissez-les. Ils vont dans le dossier des documents de la mission (souvent `documents/`).
Formats acceptés : PDF, Office, images, texte, audio et vidéo, 50 Mo au plus par fichier. Un fichier du
même nom n'est jamais remplacé : renommez la nouvelle version.

![Dépôt de documents](captures/19-deposer.png)

Après le dépôt, cliquez sur **Prévenir l'agent** : la page lui envoie le message affiché (« J'ai déposé ce
document : documents/reglement-sinistres.pdf »). Il convertit le document et vous dit s'il change quelque
chose. S'il travaille déjà, attendez la fin de sa réponse et cliquez à nouveau.

## Chercher des progiciels sur le web

L'agent n'a jamais accès au web. Quand vous lui demandez de comparer des logiciels du marché, il prépare une fiche
de recherche générique ; vous la relisez et l'envoyez vous-même :

1. Cliquez sur **Recherche web** : la page montre le texte exact qui va sortir, et rien d'autre ne part.
2. Vérifiez qu'aucun mot ne désigne le client ou son projet. Un mot présent aussi dans le nom de la mission est
   signalé : confirmez qu'il est neutre, ou demandez à l'agent de reprendre la fiche.
3. **Lancer la recherche** : quelques minutes au plus. L'agent reçoit la liste des produits et continue ; s'il
   travaillait déjà, cliquez sur **Prévenir l'agent** quand il a fini.

Les produits trouvés viennent du web : relisez les sources avant de les citer. Le nombre de recherches par session
est limité. Sans le bouton, demandez à un mainteneur de la mission de l'ouvrir.

## Photos d'étape

Une photo garde l'état de toute la mission pour y revenir en cas de problème. L'agent en prend une à chaque
étape validée ; vous pouvez en prendre une vous-même (bouton **Photos**, donnez-lui un nom), ou demander à
l'agent d'en prendre une (« prends une photo avant les corrections du client »).

![Photos d'étape](captures/20-photos.png)

**Revenir à cette photo** remet les fichiers de la mission dans l'état de la photo, après confirmation.
L'état courant est gardé d'abord et l'historique n'est jamais réécrit : un retour se défait. Ce n'est pas
possible pendant que l'agent travaille ; la conversation, elle, n'est pas remise en arrière :
cliquez sur **Prévenir l'agent** pour qu'il reparte du bon état.

## Télécharger les livrables validés

**Livrables validés** (page des fichiers) télécharge une archive zip des livrables des étapes validées de
chaque parcours, **dans la version que vous avez validée**, même si un fichier a changé depuis. Un
`LISEZMOI.md` range les fichiers par parcours et par étape, et nomme ceux qui ont été écartés. Le bouton
sert aussi aux relecteurs, sans passer par GitLab.

## Être prévenu quand l'agent a fini

**Me prévenir**, en haut de la page des missions, affiche une notification du navigateur quand l'agent d'une de vos
sessions finit de répondre ou attend votre validation. Gardez un onglet du hub ouvert ; celui de la session peut
être fermé. Le même bouton existe dans la session : il prévient quand son onglet n'est pas à l'écran. Le navigateur
demande votre accord la première fois.

## Lancer une suite

**Lancer une suite**, dans le menu « … » de la carte, repart d'une mission déjà menée : une **évolution** (demande de
changement, écarts, impacts et chiffrage) ou une **restitution** (présenter la solution au comité ou aux décideurs).
Décrivez votre demande : une nouvelle conversation s'ouvre et l'agent vérifie d'abord que les étapes dont il part sont
validées. L'agent ne doit pas être en train de travailler.

![Lancer une suite](captures/29-suite.png)

## Télécharger le projet complet

**Projet complet** (page des fichiers, réservé au propriétaire de la session) télécharge **tous** les
fichiers de la mission en zip, travail en cours compris, pour continuer sur votre poste : décompressez
l'archive et ouvrez le dossier avec votre agent. La conversation y est aussi (`conversation.md`) ; les photos
d'étape et l'historique n'y sont pas. Un `LISEZMOI.md`, à côté du dossier, nomme les fichiers écartés.

**Conversation**, à côté, télécharge seulement vos échanges avec l'agent, en Markdown. Les outils qu'il a utilisés y
tiennent en une ligne, sans leur résultat.

Pour une [mission éphémère](premiers-pas.md#une-mission-éphémère), c'est la façon de garder votre travail sans
GitLab : **Télécharger**, sur la carte, ouvre cette page. La carte dit ensuite « Projet téléchargé », ou combien
de changements sont arrivés depuis.

## Envoyer son travail dans GitLab

Votre travail est enregistré dans votre espace au fil de l'eau (une réponse de l'agent donne un
enregistrement), mais il ne part dans GitLab que quand vous l'envoyez :

- par **Envoyer** sur la carte de la session, avec une note facultative pour l'équipe ;
- à chaque entrée dans la session et à chaque **Déconnecter**.

![Envoyer, avec une note pour l'équipe](captures/21-envoyer.png)

L'envoi se fait à votre nom : les modifications portent votre nom dans GitLab, qui vérifie vos droits.
Il ouvre (ou met à jour) une **demande de fusion** de votre branche vers la branche principale de la
mission, titrée par votre note ; un mainteneur la relit puis l'accepte. En mode expert, le lien
« Demande de fusion !N » s'affiche sur la carte.

La carte dit où en est l'envoi : « Tout votre travail est enregistré dans GitLab (le…) », « N changements
pas encore envoyés », un envoi en échec avec sa raison, ou un conflit. Le résultat arrive aussi en
notification.

![Travail envoyé](captures/22-envoye.png)

**En cas de conflit** (la branche a été modifiée ailleurs de façon incompatible), rien n'est écrasé : votre
travail part sur une branche de secours (`session/<identifiant>-secours-<date>`) et les envois suivants y
vont. Prévenez un mainteneur pour réconcilier les deux.

Une modification faite entre-temps sur votre branche, dans GitLab ou depuis un poste, est reprise dans
votre espace au prochain envoi.

## Quitter, mettre en pause, supprimer

- **Déconnecter** (en haut à droite de la session) envoie votre travail, met la session en pause et vous
  ramène à l'accueil. Vous pouvez quitter la page de suivi : l'action continue.

  ![Déconnexion : envoi puis pause](captures/23-deconnecter.png)

- **Mettre en pause** (menu **…** de la carte) fait la même chose depuis l'accueil. Une session inutilisée
  se met aussi en pause toute seule. Fichiers, historique et conversation sont gardés : **Continuer** la
  relance en une minute environ.
- **Rétention** : un espace qui n'a pas servi depuis 21 jours est supprimé, envoyé ou non. Envoyez votre
  travail avant. Mission éphémère : 3 jours, la date est sur la carte.
- **Supprimer** (menu **…**) supprime la session et son espace. Le hub envoie d'abord votre travail ; s'il
  n'y parvient pas, il vous demande de confirmer avant de perdre ce qui n'est pas dans GitLab. La mission
  et votre branche GitLab restent : une nouvelle session repart de la branche.
- **Se déconnecter** (bandeau) ferme votre connexion au hub et les pages de session ouvertes avec elle. Vos sessions et
  votre travail restent, et l'agent finit ce qu'il a commencé.
