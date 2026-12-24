# Partager et questions fréquentes

Inviter un relecteur, qui peut faire quoi, et les questions qui reviennent. [Retour au guide](README.md).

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
photos, et ne peut rien modifier. Son passage ne retarde pas la mise en pause de la session ;
un commentaire la réveille si elle est en pause.

![Conversation vue par un relecteur](captures/26-relecteur-conversation.png)

### Commenter une session

Le relecteur clique sur **Commenter**, sous **À relire**, et écrit ses remarques. La carte du propriétaire annonce les
commentaires à lire. Il choisit pour chacun : **Transmettre à l'agent** l'envoie dans la conversation, **Écarter** le met
de côté. L'agent ne voit que les commentaires transmis, et propose avant de modifier.

![Commentaires vus par le propriétaire de la session](captures/27-commentaires.png)

## Passer la main à un collègue

Congés, relais entre équipes : dans le menu **…** de la carte, **Passer la main**, puis le nom d'utilisateur GitLab du
collègue. Il doit pouvoir modifier la mission et ne pas y avoir déjà une session. Votre travail part dans GitLab et
votre session est mise en pause. Sur son accueil, il clique sur **Reprendre la mission** : sa session démarre sur
votre travail et l'agent lui résume la mission (demande, décisions, questions ouvertes, suite). Il ne voit pas vos
conversations. La proposition expire après 21 jours et s'annule depuis la même page.

![Passer la main à un collègue](captures/28-passer-la-main.png)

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
modèle. Une recherche de progiciels peut partir sur le web, mais seulement avec le texte que vous avez relu et
envoyé (voir [Chercher des progiciels](travailler.md#chercher-des-progiciels-sur-le-web)).

**J'ai perdu le fil de la conversation.** Le journal (`journal.md`) et l'accueil disent où en est chaque
parcours. Demandez à l'agent « fais le point ».

**L'envoi est en échec.** La carte donne la raison (droits, GitLab injoignable...). Réessayez ; votre
travail reste dans l'espace en attendant.

**Que deviennent mes données ?** Le contenu de la mission reste dans votre espace et dans GitLab ; seul le
modèle choisi par votre équipe (LiteLLM ou Azure AI Foundry) le lit, et l'agent ne peut l'envoyer nulle part ailleurs.
