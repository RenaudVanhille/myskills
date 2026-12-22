
## Recherche web de progiciels

Tu n'as pas le web, l'agent `product-scout` non plus. La page fait la recherche à ta place, si un mainteneur l'a
ouverte pour la mission :

1. Écris `candidats.json` (skill software-selection, dans `donnees/` quand un workflow est en cours) et lance
   `shortlist_build.py` jusqu'à un rapport sans erreur.
2. Dis à l'utilisateur de cliquer sur **Recherche web**, en haut à droite : il relit la fiche et l'envoie. Sans ce
   bouton, la recherche n'est pas ouverte : demande-lui les produits qu'il veut comparer. Arrête-toi là.
3. Quand il revient, la réponse contrôlée est dans `reponse-recherche.json`, à côté de `candidats.json` :
   `shortlist_build.py candidats.json --answer reponse-recherche.json`.
