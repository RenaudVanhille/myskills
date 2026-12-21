<!-- Fichier généré par scripts/build.py depuis skills/accessibility-audit/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `accessibility-audit`

[Tous les agents et skills](../README.md)

Audit d'accessibilité RGAA 4.1.2 d'un site ou de pages HTML existantes : vérifie en local (navigateur Playwright, réseau coupé : images sans alternative, contrastes, titres, champs sans étiquette, langue, zoom...) rattachés aux critères RGAA, grille des 106 critères préremplie à compléter, taux de conformité, déclaration d'accessibilité et plan d'actions.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Pages HTML existantes (fichiers locaux, avec leurs CSS et images)
- Grille d'audit audit.json : un statut par critère RGAA 4.1.2

## Sorties

- auto.json : écarts détectés automatiquement, par page et par critère
- audit-rgaa.md et audit-rgaa.csv : grille, taux par thématique, plan d'actions
- declaration-accessibilite.md : déclaration d'accessibilité (article 47 de la loi n° 2005-102)

## Scripts

### `rgaa_audit.py`

Ouvre chaque page dans un navigateur local, réseau coupé, et rattache aux critères RGAA les écarts détectables sans jugement (alternatives, contrastes, titres, étiquettes, langue, zoom, 320 px...).

```text
uv run scripts/rgaa_audit.py PAGE.html|DOSSIER [...] --out auto.json
```

| Option | Effet |
| --- | --- |
| `PAGE.html|DOSSIER` | pages à auditer, ou dossiers dont toutes les pages .html sont auditées |
| `--out` | constats automatiques (auto.json) pour rgaa_review.py --draft |

Codes de sortie : 0 constats écrits ; 1 page introuvable ou navigateur absent ; rien n'est écrit.

### `rgaa_review.py`

Écrit la grille des 106 critères préremplie (--draft), puis contrôle la grille jugée, calcule le taux et l'état de conformité et écrit l'audit, le plan d'actions et la déclaration d'accessibilité.

```text
uv run scripts/rgaa_review.py --draft --site NOM [--auto auto.json] [--today AAAA-MM-JJ] --out audit.json | audit.json [--auto auto.json] [--out-dir DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `audit.json` | grille jugée |
| `--draft` | écrit la grille des 106 critères à compléter, jamais par-dessus un fichier existant |
| `--site` | --draft : nom du site ou du service audité |
| `--auto` | constats de rgaa_audit.py : préremplissent la grille, contredisent un conforme non expliqué |
| `--today` | --draft : date de l'audit (AAAA-MM-JJ, défaut : aujourd'hui) |
| `--out` | --draft : grille à écrire |
| `--out-dir` | dossier des fichiers produits (défaut : celui de la grille) |
| `--schema` | affiche le schéma JSON de la grille sur une ligne, puis s'arrête |

Codes de sortie : 0 grille écrite (--draft) ou audit et déclaration écrits ; 1 grille invalide ou incomplète, fichier déjà présent ; rien n'est écrit.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **accessibilite-auto** : Navigateur, d'où --slow. Contrôles automatiques RGAA de deux pages locales, réseau coupé (police distante bloquée) : page saine sans écart ; page fautive : image sans alt, cadre sans titre, contraste, vidéo sans sous-titres, tableau sans en-tête, lien et bouton sans intitulé, doctype, identifiant en double, langue, titre, h1 et niveau sauté, main, zoom bloqué, défilement à 320 px, champs sans étiquette ; page absente refusée sans fichier.
- **accessibilite-grille** : Grille RGAA 4.1.2 préremplie par les constats (16 non conformes, 90 à évaluer), jamais écrasée ; grille jugée : taux 69 / 85 = 81,2 %, partiellement conforme, provisoire (un critère à évaluer), déclaration et plan d'actions ; conforme contredit par un contrôle automatique, critère en double, absent ou inconnu, page inconnue, contact vide refusés ; grille hors schéma refusée ; aucun fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/accessibility-audit/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/accessibility-audit/contract.json)
