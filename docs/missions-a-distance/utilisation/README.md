# Guide de l'utilisateur des missions à distance

Ce guide s'adresse à ceux qui mènent ou suivent une mission depuis le hub : consultants, architectes, chefs
de projet, relecteurs. Il ne demande rien d'installer : un navigateur et un compte GitLab suffisent. Le
déploiement du hub est décrit dans [Exploitation](../README.md#exploitation), son architecture dans
[Architecture](../architecture/README.md).

> Les captures viennent du hub lancé en dev local, avec un GitLab et un modèle simulés : les adresses
> (`hub.localhost`, `gitlab.localhost`), les comptes (alice, bob) et les réponses de l'agent sont des exemples.
> Les écrans, les boutons et les messages sont ceux du vrai hub.

## Sommaire

1. [Premiers pas](premiers-pas.md) : se connecter, l'accueil, créer une mission, les missions à mener sur
   votre poste, ouvrir son espace de travail.
2. [Travailler dans une mission](travailler.md) : l'agent, les fichiers, déposer des documents, photos
   d'étape, livrables validés, envoyer son travail dans GitLab, quitter ou supprimer.
3. [Partager et questions fréquentes](partager.md) : inviter un relecteur, qui peut faire quoi, questions
   fréquentes.

## En deux mots

- Une **mission** est un projet GitLab : documents d'entrée, livrables, journal des décisions.
- Votre **espace de travail** (la session) est votre copie de la mission, en ligne, avec un **agent** qui
  lit les documents, rédige et prépare les livrables étape par étape. Vous lui parlez dans une
  conversation ; vous validez chaque étape.
- Rien ne part dans GitLab sans vous : vous **envoyez** votre travail quand vous le décidez, sur votre
  propre branche, et une demande de fusion est ouverte pour l'équipe.
- Les fichiers se lisent dans l'espace de travail mais ne s'y modifient pas à la main : les corrections
  passent par la conversation avec l'agent, les retouches manuelles par GitLab ou un poste local.
