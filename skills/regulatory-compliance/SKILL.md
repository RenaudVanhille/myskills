---
name: regulatory-compliance
description: "Conformité réglementaire européenne d'une solution : DORA (secteur financier), NIS2 (cybersécurité des entités essentielles et importantes), Data Act (données et changement de fournisseur cloud), Cyber Resilience Act (produits numériques), directive accessibilité et PCI DSS (paiement par carte). Grille des obligations rapprochée des exigences, des menaces et des preuves, couverture et plan d'actions des écarts. À utiliser pour une matrice de conformité à l'un de ces textes ou une exigence réglementaire d'appel d'offres ; le RGPD relève de data-protection."
---

# regulatory-compliance

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Le script
écrit la grille, vérifie les preuves et calcule ; vous jugez chaque
obligation. Ne relisez pas les fichiers produits : lisez le rapport. Le
RGPD relève de `data-protection`, la qualification de l'hébergeur
(SecNumCloud, HDS) de `well-architected-review`.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Grille de conformité (reglementaire.json) : statut, raison, preuves et plan d'actions par obligation, écrite d'abord par reg_check.py --draft ; Référentiels (references/referentiels.json) : obligations résumées de DORA, de NIS2, du Data Act, du Cyber Resilience Act, de la directive accessibilité (UE) 2019/882 et numéros d'exigence de PCI DSS, avec des mots-clés pour les indices du brouillon ; Facultatif : exigences.json (requirements-catalog) pour les indices et les preuves, <sujet>.threats.json (threat-model) pour les preuves par menace.
- **Sorties** : <nom>.md : couverture par référentiel, matrice obligation par obligation (statut, preuves, raison), plan d'actions des écarts, portée du référentiel ; <nom>.csv relu.
- **`reg_check.py`** : Contrôle la conformité d'une solution aux référentiels demandés (DORA, NIS2, Data Act, Cyber Resilience Act, accessibilité, PCI DSS) : avec --draft, écrit la grille des obligations des référentiels demandés avec en indice les exigences dont le texte touche chaque obligation ; contrôle chaque obligation évaluée une fois, raison de tout statut autre que couvert, preuve d'une obligation couverte ou partielle (exigence, menace ou fichier du dossier, vérifiés ; exigences seules signalées), action, propriétaire et échéance d'un écart ; calcule la couverture par référentiel ; écrit la matrice et le plan d'actions, et le CSV relu. Rapport JSON (0 succès, 1 erreur ; grille validée, `--schema` affiche son JSON Schema). Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `threat-model` : aucun modèle de menaces : le faire pour prouver les obligations de protection et de détection.
- **Passe la main** au skill `data-protection` : la solution traite des données personnelles : registre et AIPD RGPD en plus de DORA et NIS2.
- **Passe la main** au skill `risk-register` : un écart à une obligation pèse sur l'offre ou le projet : le chiffrer comme risque réglementaire.

## 1. Choisir les référentiels

DORA s'applique aux entités financières (banques, assurances, entreprises
d'investissement, établissements de paiement...) et, par contrat, à leurs
prestataires de TIC ; NIS2 aux entités essentielles et importantes des
secteurs de la directive, selon la loi nationale. Selon la solution :

- `data-act` : produit connecté, ou service cloud (dont SaaS) vendu à des
  clients de l'Union, pour la réversibilité et l'export des données ;
- `cra` : logiciel ou matériel mis sur le marché de l'Union ;
- `accessibilite` : service aux consommateurs, borne ou terminal ;
- `pci-dss` : données de carte de paiement.

Ne demandez que ceux qui s'appliquent : `--frameworks dora,nis2,data-act`.
En cas de doute sur le champ, dites-le plutôt que de conclure : c'est une
question juridique.

```bash
uv run scripts/reg_check.py reglementaire.json --draft --frameworks dora,nis2 --title "Portail" --requirements exigences.json
```

La grille donne chaque obligation (`_article`, `_obligation`) au statut
`a-evaluer` et, dans `_indices`, les exigences dont le texte la touche :
des pistes, jamais une preuve. Vérifiez d'abord que les exigences
(`requirements_title` du rapport), les menaces et les documents parlent de la
même solution : une preuve d'un autre projet ne compte pas, dites-le.

## 2. Évaluer chaque obligation

- `status` : `couvert`, `partiel`, `non-couvert` ou `non-applicable` ;
- `why` : obligatoire sauf pour un couvert ; un non applicable dit
  pourquoi l'entité n'y est pas soumise (par exemple, TLPT réservé aux
  entités désignées) ;
- `evidence` pour un couvert ou un partiel : `requirement` (exigence),
  `threat` (menace du modèle STRIDE, `<sujet>.threats.json`) ou `file`
  (document du dossier : politique, plan de continuité, contrat, dossier
  d'architecture). Une exigence dit ce qui est demandé, pas ce qui est en
  place : seule, elle ne vaut ni un couvert ni un partiel. Le script signale
  ces statuts (`warnings`) : ajoutez une preuve, ou passez en `non-couvert`.
  De même, une mesure de menace seulement proposée n'est pas en place ;
- pour un partiel ou un non-couvert : `action`, `owner`, `due`.

Une obligation organisationnelle (gouvernance, notification à
l'autorité) n'est couverte que par une preuve de l'organisation, pas par
la solution technique : dites-le plutôt que de la marquer couverte.

```bash
uv run scripts/reg_check.py reglementaire.json --requirements exigences.json --threats schemas/architecture.threats.json
```

Le script écrit `reglementaire.md` (couverture par référentiel, matrice,
plan d'actions, portée) et `reglementaire.csv`. Les libellés des
obligations sont des résumés : les actes délégués (RTS, ITS) et la
transposition nationale de NIS2 se vérifient pour chaque mission.
