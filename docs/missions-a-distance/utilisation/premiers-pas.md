# Premiers pas sur le hub

Se connecter, découvrir l'accueil, créer une mission et ouvrir son espace de travail. [Retour au guide](README.md).

## Se connecter

Ouvrez l'adresse du hub que vous a donnée votre équipe et cliquez sur **Se connecter avec GitLab**. GitLab
vous demande d'autoriser le hub la première fois.

![Page de connexion du hub](captures/01-connexion.png)

Le hub ne voit que les missions que GitLab vous ouvre. Votre connexion dure quelques heures ; au-delà, il
suffit de vous reconnecter : rien n'est perdu.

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

- **À faire par vous** : les étapes de vos sessions qui attendent votre validation. **Relire** ouvre
  les livrables de l'étape, à valider ou à faire corriger.
- **Mes espaces de travail** : une carte par session, avec l'avancement du parcours (zone, étape, ce
  qu'elle attend), la barre des zones (lecture, cadrage, solutioning, chiffrage, restitution), l'état de
  l'envoi vers GitLab et les boutons **Continuer**, **Envoyer**, **Relecteurs** et **…** (suite, passer
  la main, pause, suppression).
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
(évolution, restitution) se lancent [depuis la carte de la mission](travailler.md#lancer-une-suite), pas d'ici.

### 2. Nom et description

Donnez un nom court, choisissez le groupe GitLab qui accueillera le projet et décrivez la mission en une
phrase (client, besoin, échéance) : l'agent s'en sert pour démarrer.

![Nom et description](captures/09-creation-nom.png)

**Documents de départ** joint jusqu'à 20 fichiers (cahier des charges, comptes rendus, schémas). Gardez la page
ouverte : ils partent dès que votre espace est prêt, et l'agent les connaît à son premier message.

Pour une avant-vente, choisissez comment l'agent avance : **pas à pas** (vous validez chaque étape),
**semi-automatique** (il s'arrête au go / no-go, au choix de la solution et au chiffrage) ou **automatique**
(vous relisez tout à la fin). Voir
[le mode hypothèses](../../utiliser/missions.md#avancer-seul--le-mode-hypothèses).

### 3. Récapitulatif

Le récapitulatif rappelle ce qui va se passer : le projet est créé **privé** dans GitLab, avec le squelette
de la mission, et vous en êtes Maintainer. Ajoutez vos collègues dans GitLab (rôle Developer pour
travailler, Reporter pour suivre). **Créer et ouvrir** crée le projet puis ouvre votre espace de travail.

![Récapitulatif de la création](captures/10-creation-recapitulatif.png)

### Une mission éphémère

Si votre équipe l'a activé, l'étape du nom demande **Où garder le travail ?** Avec **Mission éphémère**,
aucun projet n'est créé dans GitLab : vous seul avez accès à l'espace, et vous téléchargez le projet en zip
quand vous voulez. Sans visite pendant 3 jours (réglage de votre équipe), tout est **supprimé
définitivement** ; la date est sur la carte. Il n'y a ni relecteur, ni travail à plusieurs. Les parcours à mener
sur votre poste ne le proposent pas.

Vous changez d'avis ? **Enregistrer dans GitLab**, sur la carte, crée le projet et y envoie tout votre travail. La
mission devient ordinaire : elle n'est plus supprimée après 3 jours et vous pouvez inviter des relecteurs. La
conversation continue là où elle en était.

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
[Envoyer](travailler.md#envoyer-son-travail-dans-gitlab)).
