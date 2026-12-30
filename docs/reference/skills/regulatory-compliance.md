<!-- Fichier généré par scripts/build.py depuis skills/regulatory-compliance/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `regulatory-compliance`

[Tous les agents et skills](../README.md)

Conformité réglementaire européenne d'une solution : DORA (secteur financier), NIS2 (cybersécurité des entités essentielles et importantes), Data Act (données et changement de fournisseur cloud), Cyber Resilience Act (produits numériques), directive accessibilité et PCI DSS (paiement par carte). Grille des obligations rapprochée des exigences, des menaces et des preuves, couverture et plan d'actions des écarts. À utiliser pour une matrice de conformité à l'un de ces textes ou une exigence réglementaire d'appel d'offres ; le RGPD relève de data-protection.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Grille de conformité (reglementaire.json) : statut, raison, preuves et plan d'actions par obligation, écrite d'abord par reg_check.py --draft
- Référentiels (references/referentiels.json) : obligations résumées de DORA, de NIS2, du Data Act, du Cyber Resilience Act, de la directive accessibilité (UE) 2019/882 et numéros d'exigence de PCI DSS, avec des mots-clés pour les indices du brouillon
- Facultatif : exigences.json (requirements-catalog) pour les indices et les preuves, &lt;sujet&gt;.threats.json (threat-model) pour les preuves par menace

## Sorties

- &lt;nom&gt;.md : couverture par référentiel, matrice obligation par obligation (statut, preuves, raison), plan d'actions des écarts, portée du référentiel ; &lt;nom&gt;.csv relu

## Scripts

### `reg_check.py`

Contrôle la conformité d'une solution aux référentiels demandés (DORA, NIS2, Data Act, Cyber Resilience Act, accessibilité, PCI DSS) : avec --draft, écrit la grille des obligations des référentiels demandés avec en indice les exigences dont le texte touche chaque obligation ; contrôle chaque obligation évaluée une fois, raison de tout statut autre que couvert, preuve d'une obligation couverte ou partielle (exigence, menace ou fichier du dossier, vérifiés ; exigences seules signalées), action, propriétaire et échéance d'un écart ; calcule la couverture par référentiel ; écrit la matrice et le plan d'actions, et le CSV relu. Rapport JSON (0 succès, 1 erreur ; grille validée, `--schema` affiche son JSON Schema).

```text
uv run scripts/reg_check.py reglementaire.json [--out-dir DOSSIER] [--requirements exigences.json] [--threats T.json] | reglementaire.json --draft [--frameworks dora,nis2] [--title TITRE] [--requirements exigences.json] | --schema
```

| Option | Effet |
| --- | --- |
| `reglementaire.json` | grille de conformité ; fichiers de preuve relatifs à ce fichier |
| `--draft` | écrit la grille des obligations à évaluer, jamais par-dessus un fichier existant |
| `--frameworks` | avec --draft : référentiels (dora, nis2, data-act, cra, accessibilite, pci-dss), séparés par des virgules (défaut : dora,nis2) |
| `--title` | avec --draft : titre de la solution |
| `--requirements` | exigences.json : indices du brouillon, exigences citées en preuve vérifiées |
| `--threats` | &lt;sujet&gt;.threats.json de threat-model : menaces citées en preuve vérifiées |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--schema` | affiche le schéma JSON de la grille sur une ligne, puis s'arrête |

Codes de sortie : 0 matrice écrite, ou grille écrite avec --draft ; 1 grille invalide, obligation inconnue, hors référentiel, en double ou non évaluée, raison, preuve, action, propriétaire ou échéance manquante, preuve introuvable, référentiel inconnu ; aucun fichier produit.

## Liens avec les autres skills et agents

- Passe la main à [`threat-model`](threat-model.md) : aucun modèle de menaces : le faire pour prouver les obligations de protection et de détection.
- Passe la main à [`data-protection`](data-protection.md) : la solution traite des données personnelles : registre et AIPD RGPD en plus de DORA et NIS2.
- Passe la main à [`risk-register`](risk-register.md) : un écart à une obligation pèse sur l'offre ou le projet : le chiffrer comme risque réglementaire.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **regulatory-compliance** : DORA et NIS2 : grille des 32 obligations écrite par --draft avec les exigences en indice, jamais réécrite, autres référentiels européens (Data Act, CRA, accessibilité, PCI DSS), référentiel inconnu refusé ; grille remplie : couverture par référentiel (partiel = 0,5), preuves vérifiées (exigence, menace, fichier), plan d'actions, statuts appuyés par des exigences seules signalés (une menace ou un fichier suffit) ; grille invalide refusée d'un coup ; grille incohérente (preuve manquante, doublon, référentiel non demandé, écart sans action, exigence inconnue, obligations non évaluées) refusée sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/regulatory-compliance/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/regulatory-compliance/contract.json)
