---
name: accessibility-audit
description: "Audit d'accessibilité RGAA 4.1.2 d'un site ou de pages HTML existantes : vérifie en local (navigateur Playwright, réseau coupé : images sans alternative, contrastes, titres, champs sans étiquette, langue, zoom...) rattachés aux critères RGAA, grille des 106 critères préremplie à compléter, taux de conformité, déclaration d'accessibilité et plan d'actions."
---

# accessibility-audit

Audit RGAA 4.1.2 d'un échantillon de pages HTML locales. Les scripts ouvrent les
pages, repèrent les écarts mécaniques, tiennent la grille et écrivent la
déclaration ; le modèle juge chaque critère. Pour les pages produites par
`mockup-to-html`, son `ux_review.py` reste le contrôle de conception ; ce skill
audite des pages existantes et rend la déclaration.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Pages HTML existantes (fichiers locaux, avec leurs CSS et images) ; Grille d'audit audit.json : un statut par critère RGAA 4.1.2.
- **Sorties** : auto.json : écarts détectés automatiquement, par page et par critère ; audit-rgaa.md et audit-rgaa.csv : grille, taux par thématique, plan d'actions ; declaration-accessibilite.md : déclaration d'accessibilité (article 47 de la loi n° 2005-102).
- **`rgaa_audit.py`** : Ouvre chaque page dans un navigateur local, réseau coupé, et rattache aux critères RGAA les écarts détectables sans jugement (alternatives, contrastes, titres, étiquettes, langue, zoom, 320 px...). Rapport JSON (0 succès, 1 erreur).
- **`rgaa_review.py`** : Écrit la grille des 106 critères préremplie (--draft), puis contrôle la grille jugée, calcule le taux et l'état de conformité et écrit l'audit, le plan d'actions et la déclaration d'accessibilité. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.

## 1. Contrôles automatiques

```bash
uv run scripts/rgaa_audit.py pages/ --out audit/auto.json
```

Chaque page est ouverte dans le navigateur local, réseau coupé : seuls les
fichiers de son dossier sont servis (`blocked` liste ce qui n'a pas été
chargé : une police ou un script distant absents peuvent changer le résultat).
Les écarts trouvés sont des non-conformités sûres ; leur absence ne prouve
rien : un contrôle automatique couvre une petite part des critères.

## 2. Grille préremplie

```bash
uv run scripts/rgaa_review.py --draft --site "Portail sinistres" --auto audit/auto.json --out audit/audit.json
```

106 critères : `non-conforme` (avec `why` et `pages`) là où un écart a été
trouvé, `a-evaluer` ailleurs ; `_controle` signale un critère contrôlé en
partie sans écart. Le fichier existant n'est jamais écrasé.

## 3. Juger chaque critère

Compléter `entity`, `contact`, `environment` (navigateur, lecteur d'écran),
puis pour chaque critère, sur toutes les pages de l'échantillon, en lisant le
HTML (et la capture si besoin) :

- `conforme` : respecté sur toutes les pages ; contredit par `auto.json`, il
  faut expliquer la fausse alerte dans `why` ;
- `non-conforme` : `why` (constat), `action` (correction), `owner`, `due`,
  `pages` concernées ;
- `non-applicable` : rien de concerné (pas de vidéo, pas de cadre) ;
- `derogation` : charge disproportionnée justifiée dans `why`.

Un critère qui demande un test manuel impossible ici (lecteur d'écran,
restitution vocale) reste `a-evaluer` : la déclaration est alors provisoire.

## 4. Taux, plan d'actions et déclaration

```bash
uv run scripts/rgaa_review.py audit/audit.json --auto audit/auto.json
```

Taux = conformes / (conformes + non conformes) ; état totalement conforme à
100 %, partiellement dès 50 %, non conforme en dessous. Écrit
`audit-rgaa.md` (thématiques, plan d'actions, dérogations, critères à
évaluer), `audit-rgaa.csv` et `declaration-accessibilite.md`. Code 1 et
`errors` si la grille est invalide (critère absent ou en double, raison ou
action manquante) : corriger chaque chemin signalé, puis relancer.

Référentiel : `references/rgaa-4.1.2.json` (DINUM, Licence Ouverte 2.0), lu
par le script ; ne pas le charger.
