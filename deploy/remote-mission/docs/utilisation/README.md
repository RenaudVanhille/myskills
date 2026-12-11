# Guide de l'utilisateur des missions à distance

Ce guide s'adresse à ceux qui mènent ou suivent une mission depuis le hub : consultants, architectes, chefs
de projet, relecteurs. Il ne demande rien d'installer : un navigateur et un compte GitLab suffisent. Le
déploiement du hub est décrit dans [le README du dossier](../../README.md), son architecture dans
[docs/README.md](../README.md).

> Les captures viennent du hub lancé en dev local, avec un GitLab et un modèle simulés : les adresses
> (`hub.localhost`, `gitlab.localhost`), les comptes (alice, bob) et les réponses de l'agent sont des exemples.
> Les écrans, les boutons et les messages sont ceux du vrai hub.

## Sommaire

1. [En deux mots](#en-deux-mots)
2. [Se connecter](#se-connecter)
3. [L'accueil](#laccueil)
4. [Créer une mission](#créer-une-mission)
5. [Les missions à mener sur votre poste](#les-missions-à-mener-sur-votre-poste)
6. [Ouvrir son espace de travail](#ouvrir-son-espace-de-travail)
7. [Travailler avec l'agent](#travailler-avec-lagent)
8. [Lire les fichiers de la mission](#lire-les-fichiers-de-la-mission)
9. [Déposer des documents](#déposer-des-documents)
10. [Photos d'étape](#photos-détape)
11. [Télécharger les livrables validés](#télécharger-les-livrables-validés)
12. [Envoyer son travail dans GitLab](#envoyer-son-travail-dans-gitlab)
13. [Quitter, mettre en pause, supprimer](#quitter-mettre-en-pause-supprimer)
14. [Inviter un relecteur](#inviter-un-relecteur)
15. [Qui peut faire quoi](#qui-peut-faire-quoi)
16. [Questions fréquentes](#questions-fréquentes)

## En deux mots

- Une **mission** est un projet GitLab : documents d'entrée, livrables, journal des décisions.
- Votre **espace de travail** (la session) est votre copie de la mission, en ligne, avec un **agent** qui
  lit les documents, rédige et prépare les livrables étape par étape. Vous lui parlez dans une
  conversation ; vous validez chaque étape.
- Rien ne part dans GitLab sans vous : vous **envoyez** votre travail quand vous le décidez, sur votre
  propre branche, et une demande de fusion est ouverte pour l'équipe.
- Les fichiers se lisent dans l'espace de travail mais ne s'y modifient pas à la main : les corrections
  passent par la conversation avec l'agent, les retouches manuelles par GitLab ou un poste local.

## Se connecter

Ouvrez l'adresse du hub que vous a donnée votre équipe et cliquez sur **Se connecter avec GitLab**. GitLab
vous demande d'autoriser le hub la première fois.

![Page de connexion du hub](captures/01-connexion.png)

Le hub ne voit que les missions que GitLab vous ouvre. Votre connexion dure quelques heures ; au-delà, ou
après une mise à jour du hub, il suffit de vous reconnecter : rien n'est perdu.

## L'accueil

### Première visite

Sans mission ni session, l'accueil explique les premiers pas : choisir une mission, ouvrir son espace,
discuter puis envoyer. Le bouton **Créer ma première mission** lance l'assistant de création ; la liste
**Toutes vos missions** montre celles qui existent déjà.

![Accueil d'une première visite](captures/02-premiers-pas.png)

Une **visite guidée** montre chaque bouton en une minute. Elle s'ouvre seule la première fois et se relance
à tout moment par **Visite guidée** dans le bandeau.

![Visite guidée](captures/03-visite-guidee.png)

### Au quotidien

Une fois au travail, l'accueil met en avant :

- **À faire par vous** : les étapes de vos sessions qui attendent votre validation. **Relire** ouvre la
  session sur la conversation.
- **Mes espaces de travail** : une carte par session, avec l'avancement du parcours (zone, étape, ce
  qu'elle attend), la barre des zones (lecture, cadrage, solutioning, chiffrage, restitution), l'état de
  l'envoi vers GitLab et les boutons **Continuer**, **Envoyer**, **Relecteurs** et **…** (pause,
  suppression).
- **À relire** : les sessions de collègues où vous êtes invité comme relecteur.
- **Toutes vos missions** : recherche par nom, groupe ou description, et filtres « Avec ma session » et
  « Où d'autres travaillent ». Une mission où un collègue a une session ouverte le signale.

![Accueil avec une session ouverte](captures/04-accueil-session.png)

Chaque carte se met à jour seule : inutile de recharger la page pendant une action.

### Mode simple ou expert

Le mode **Simple** (par défaut) garde des mots de tous les jours : « Continuer », « Envoyer », « Mettre
en pause ». Le mode **Expert** montre aussi la branche de la session, la demande de fusion et le coût du
modèle, avec les termes de GitLab (« Entrer », « Publier », « Arrêter »). Le choix est gardé par votre
navigateur.

![Carte d'une session en mode expert](captures/05-mode-expert.png)

Le hub suit le thème clair ou sombre de votre système.

![Accueil en thème sombre](captures/06-accueil-sombre.png)

### Aide

Les points d'interrogation « ? » expliquent un terme au survol. La page **Aide** reprend le vocabulaire du
hub : mission, session, agent, étape et zone, envoyer, demande de fusion, relecteur, pause.

![Page d'aide](captures/07-aide.png)

## Créer une mission

**Nouvelle mission** (ou **Créer ma première mission**) ouvre un assistant en trois étapes.

### 1. Le type de mission

Le catalogue présente chaque parcours avec ce qu'il produit et son nombre d'étapes : avant-vente (réponse
à un appel d'offres), cadrage, architecture, migration vers le cloud, conformité, maquettes d'écrans,
documentation, et les méthodes proposées par votre équipe (par exemple BMAD). La recherche et les filtres
par famille aident à choisir. Les étapes facultatives d'un parcours peuvent être sautées pendant la
mission.

![Catalogue des parcours](captures/08-catalogue.png)

Plus bas, **À mener sur votre poste** regroupe les parcours qui lisent le code d'une application
(revue de dossier d'architecture, rétro-documentation, infrastructure existante) : voir
[la section suivante](#les-missions-à-mener-sur-votre-poste). **Suites d'une mission existante**
(évolution, restitution) se lancent depuis l'espace de travail de la mission concernée, pas d'ici.

### 2. Nom et description

Donnez un nom court, choisissez le groupe GitLab qui accueillera le projet et décrivez la mission en une
phrase (client, besoin, échéance) : l'agent s'en sert pour démarrer.

![Nom et description](captures/09-creation-nom.png)

### 3. Récapitulatif

Le récapitulatif rappelle ce qui va se passer : le projet est créé **privé** dans GitLab, avec le squelette
de la mission, et vous en êtes Maintainer. Ajoutez vos collègues dans GitLab (rôle Developer pour
travailler, Reporter pour suivre). **Créer et ouvrir** crée le projet puis ouvre votre espace de travail.

![Récapitulatif de la création](captures/10-creation-recapitulatif.png)

## Les missions à mener sur votre poste

Un parcours qui lit du code ne tourne pas dans le hub : le code reste sur votre poste. Le hub crée quand
même le projet GitLab (bouton **Créer le projet pour mon poste**), puis donne la marche à suivre.

![Récapitulatif d'une mission locale](captures/11-local-recapitulatif.png)

![Marche à suivre après la création](captures/12-local-cree.png)

1. Récupérez le projet avec `git clone`.
2. Mettez le code à étudier dans son dossier `code/` (ou `infra/` pour l'infrastructure).
3. Ouvrez le dossier avec votre agent (Claude Code, Copilot, OpenCode, Kiro...) où les skills myskills sont
   installés, et demandez-lui de démarrer la mission.
4. Poussez votre travail sur une branche : l'équipe le relit dans GitLab.

Dans la liste des missions, ces projets portent l'étiquette **Sur votre poste** et leur bouton mène à
GitLab. Toute autre mission peut aussi être récupérée de la même façon pour y travailler en local : les
réglages propres à la session en ligne ne sont pas dans le dépôt et ne gênent pas un usage local.

## Ouvrir son espace de travail

**Ouvrir** (sur une mission) ou **Continuer** (sur votre carte) mène à votre espace de travail. Chacun a
le sien : une session par personne et par mission, sur sa propre branche GitLab
(`session/<votre identifiant>`). Plusieurs personnes peuvent donc travailler sur la même mission sans se
gêner ; l'accueil montre qui d'autre a une session ouverte.

La première ouverture copie la mission depuis GitLab et prépare l'agent. Une page d'attente montre les
étapes réelles et se recharge toute seule ; comptez une minute, un peu plus à la création, 35 à 60 secondes
au retour d'une pause.

![Page de démarrage de la session](captures/13-demarrage.png)

À chaque entrée, le travail laissé à la visite précédente est envoyé dans GitLab (voir
[Envoyer](#envoyer-son-travail-dans-gitlab)).

## Travailler avec l'agent

L'espace de travail s'ouvre sur la conversation, à gauche, et sur le panneau des fichiers de la mission, à
droite. À la première entrée, l'agent fait de lui-même le point : sur une mission neuve, il démarre le
parcours choisi ; sur une mission existante, il dit où en est chaque parcours, ce qui attend une décision
et la prochaine action, sans rien lancer sans votre accord.

![Conversation de démarrage et panneau des fichiers](captures/14-session-demarrage.png)

Écrivez comme à un collègue. L'agent avance étape par étape et s'arrête à chaque fin d'étape pour vous
faire relire ses livrables.

- **Valider** : dites-le simplement (« je valide les exigences »). L'étape passe à « validée », une photo
  de la mission est prise et l'agent propose la suite.
- **Corriger** : décrivez ce qui ne va pas (« ajoute une exigence sur l'accessibilité RGAA niveau AA »,
  « le chiffrage du lot 2 est trop optimiste ») ; l'agent reprend l'étape.
- **Sauter une étape facultative** : dites pourquoi (« pas d'appel d'offres formel, saute le dépouillement »).
- **Revenir sur une étape déjà validée** : l'agent ne reprend que les étapes touchées par le changement.

![Un échange avec l'agent, un livrable ouvert à droite](captures/15-session-echange.png)

Cliquez sur un fichier du panneau de droite pour le lire : Markdown, tableaux et schémas Mermaid sont mis
en forme. Le panneau se met à jour quand l'agent ou un dépôt ajoute un fichier.

Ce que l'espace ne permet pas, volontairement : modifier un fichier à la main, ouvrir un terminal, lancer
des commandes, aller sur le web ou sortir de la mission. Ces protections gardent le contenu de la mission
dans l'espace et dans GitLab. Pour une retouche manuelle, modifiez le fichier dans GitLab ou sur votre
poste : votre session reprendra la modification au prochain envoi.

Trois boutons sont ajoutés en haut à droite : **Photos**, **Déposer** et **Déconnecter**, décrits plus bas.

## Lire les fichiers de la mission

**Déposer** ouvre, dans un onglet à part, la page des fichiers de la mission, en lecture seule. Elle sert
aussi à relire confortablement : le journal, les livrables et les notes du vault Obsidian y sont mis en
forme (propriétés, encadrés, liens entre notes, images, schémas Mermaid, PDF).

Le **journal** (`journal.md`) dit à tout moment ce qui est à faire, par vous ou par l'agent, et l'état de
chaque étape avec ses fichiers.

![Journal de la mission](captures/16-fichiers-journal.png)

Le **vault** se parcourt comme dans Obsidian : notes liées entre elles, rétroliens sous chaque note,
encadrés « À faire maintenant ».

![Note du vault mise en forme](captures/17-fichiers-vault.png)

Les **tableaux** (`Tableaux.base`) listent les notes d'un parcours (exigences, décisions, risques...) avec
leurs propriétés, triées et filtrées.

![Tableau des exigences](captures/18-fichiers-tableaux.png)

## Déposer des documents

**Déposer des documents** (page des fichiers) ou le bouton **Déposer** de la session : glissez vos
fichiers ou choisissez-les. Ils vont dans le dossier des documents de la mission (souvent `documents/`).
Formats acceptés : PDF, Office, images, texte, audio et vidéo, 50 Mo au plus par fichier. Un fichier du
même nom n'est jamais remplacé : renommez la nouvelle version.

![Dépôt de documents](captures/19-deposer.png)

Après le dépôt, la page donne la phrase à écrire à l'agent (par exemple « J'ai déposé
documents/reglement-sinistres.pdf ») : il convertit le document et vous dit s'il change quelque chose.

## Photos d'étape

Une photo garde l'état de toute la mission pour y revenir en cas de problème. L'agent en prend une à chaque
étape validée ; vous pouvez en prendre une vous-même (bouton **Photos**, donnez-lui un nom), ou demander à
l'agent d'en prendre une (« prends une photo avant les corrections du client »).

![Photos d'étape](captures/20-photos.png)

**Revenir à cette photo** remet les fichiers de la mission dans l'état de la photo, après confirmation.
L'état courant est gardé d'abord et l'historique n'est jamais réécrit : un retour se défait. Ce n'est pas
possible pendant que l'agent travaille ; la conversation, elle, n'est pas remise en arrière : la page
donne la phrase à écrire à l'agent pour qu'il reparte du bon état.

## Télécharger les livrables validés

**Livrables validés** (page des fichiers) télécharge une archive zip des livrables des étapes validées de
chaque parcours, **dans la version que vous avez validée**, même si un fichier a changé depuis. Un
`LISEZMOI.md` range les fichiers par parcours et par étape, et nomme ceux qui ont été écartés. Le bouton
sert aussi aux relecteurs, sans passer par GitLab.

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
  travail avant.
- **Supprimer** (menu **…**) supprime la session et son espace. Le hub envoie d'abord votre travail ; s'il
  n'y parvient pas, il vous demande de confirmer avant de perdre ce qui n'est pas dans GitLab. La mission
  et votre branche GitLab restent : une nouvelle session repart de la branche.
- **Se déconnecter** (bandeau) ferme votre connexion au hub, pas vos sessions.

## Inviter un relecteur

Un relecteur suit votre session sans pouvoir écrire à l'agent : utile pour un responsable, un expert ou un
client interne. Sur la carte de la session, **Relecteurs** : saisissez son nom d'utilisateur GitLab et
**Inviter**. Il doit pouvoir voir la mission dans GitLab. **Retirer** met fin à l'invitation ; dix
relecteurs au plus par session, et la suppression de la session emporte les invitations.

![Inviter un relecteur](captures/24-relecteurs.png)

Le relecteur trouve la session sous **À relire** sur son accueil et clique sur **Suivre**.

![Accueil du relecteur](captures/25-relecteur-accueil.png)

Il voit la conversation en texte, rechargée toutes les 15 secondes, et les fichiers de la mission
(**Fichiers de la mission**), avec les livrables validés. Il ne voit ni l'interface de l'agent, ni les
photos, et ne peut rien modifier. Son passage ne retarde pas la mise en pause de la session.

![Conversation vue par un relecteur](captures/26-relecteur-conversation.png)

## Qui peut faire quoi

Les droits viennent du rôle sur le projet GitLab de la mission ; ils sont revérifiés régulièrement, et un
accès retiré dans GitLab coupe l'entrée dans la session.

| Rôle GitLab | Voir la mission | Ouvrir une session, envoyer | Être invité comme relecteur | Créer une mission dans le groupe |
| --- | --- | --- | --- | --- |
| Reporter | oui | non | oui | non |
| Developer | oui | oui | oui | oui |
| Maintainer | oui | oui, et fusionner les demandes | oui | oui |

Ce sont les seuils par défaut ; votre équipe peut les changer. La création n'est proposée que dans les
groupes GitLab que l'équipe a ouverts à la création, et celui qui crée la mission en devient Maintainer.

## Questions fréquentes

**Je ne vois pas une mission.** Elle n'est visible que si GitLab vous l'ouvre (rôle Reporter au moins) et
si elle porte le topic des missions. Demandez l'accès au mainteneur du projet.

**Le bouton Ouvrir n'apparaît pas.** Votre rôle ne permet que la lecture : il faut le rôle Developer.

**La session met longtemps à démarrer.** La première ouverture copie la mission ; le retour d'une pause
redémarre le conteneur. La page d'attente montre l'étape en cours ; au-delà de quelques minutes, prévenez
l'équipe qui administre le hub.

**Puis-je modifier un fichier moi-même ?** Pas dans l'espace de travail : demandez la modification à
l'agent, ou faites-la dans GitLab ou sur votre poste, sur votre branche ; elle est reprise au prochain envoi.

**Puis-je travailler à plusieurs sur une mission ?** Oui : chacun a sa session et sa branche, et chaque
envoi ouvre une demande de fusion. Les mainteneurs fusionnent dans GitLab.

**L'agent peut-il envoyer mon travail ou aller sur Internet ?** Non. L'agent ne publie rien dans GitLab
(seul votre envoi le fait, avec votre accès), n'a ni terminal ni accès web, et ne voit pas les clés du
modèle.

**J'ai perdu le fil de la conversation.** Le journal (`journal.md`) et l'accueil disent où en est chaque
parcours. Demandez à l'agent « fais le point ».

**L'envoi est en échec.** La carte donne la raison (droits, GitLab injoignable...). Réessayez ; votre
travail reste dans l'espace en attendant.

**Que deviennent mes données ?** Le contenu de la mission reste dans votre espace et dans GitLab ; seul le
modèle choisi par votre équipe (LiteLLM ou Azure AI Foundry) le lit, et l'agent ne peut l'envoyer nulle part ailleurs.
