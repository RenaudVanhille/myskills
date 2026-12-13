<!-- Fichier généré par scripts/build.py depuis skills/design-system/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `design-system`

[Tous les agents et skills](../README.md)

Aide à définir un design system ou reprend celui du client (tokens W3C, variables CSS, thème MUI ou Ant Design), qui prime alors sur les maquettes : palette tirée des maquettes par script, rôles des couleurs proposés, tokens (couleurs, typographie, espacements, rayons, ombres) contrôlés (contrastes WCAG avec teinte corrigée proposée, couleurs en double, échelle irrégulière), inventaire des composants employés dans les pages, variables CSS, tokens au format W3C Design Tokens, documentation Markdown et page de référence (styleguide) rendue en local. À utiliser pour créer ou documenter un design system, une charte d'interface, des design tokens ou vérifier l'accessibilité d'une palette.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Maquettes d'écrans en image (PNG, JPEG, WebP), pour en tirer la palette
- Tokens du design system en JSON (ds_build.py --schema), souvent le brouillon de ds_extract.py relu
- Facultatif : le design system existant du client (tokens W3C, variables CSS, thème MUI ou Ant Design), qui prime sur les maquettes
- Facultatif : descriptions des pages de mockup-to-html, pour l'inventaire des composants
- Facultatif : charte graphique ou contraintes du client (couleurs imposées, niveau d'accessibilité AA ou AAA)

## Sorties

- &lt;nom&gt;.css : variables CSS (--color-*, --text-*, --space-*, --radius-*, --shadow-*)
- &lt;nom&gt;.tokens.json : tokens au format W3C Design Tokens (Style Dictionary, Tokens Studio)
- &lt;nom&gt;.md : documentation (principes, couleurs, contrastes WCAG, typographie, espacements, composants et emplois)
- &lt;nom&gt;.styleguide.json : page de référence décrite pour mockup-to-html ; avec --render, &lt;nom&gt;.styleguide.html et son rendu

## Scripts

### `ds_extract.py`

Tire la palette des maquettes en local (réduction sans lissage, comptage, fusion des couleurs proches, part de surface), propose les rôles background, text, primary, secondary, surface et border, et écrit avec --draft un brouillon de tokens valide, dont les échelles (tailles de texte, espacements, rayons) sont mesurées par ui_analyze.py de mockup-to-html s'il est installé. Avec --against, compare les maquettes à un design system fourni et liste les couleurs qui s'en écartent.

```text
uv run scripts/ds_extract.py IMAGE [...] [--colors 12] [--draft TOKENS.json] [--name NOM] [--scale 1] [--against TOKENS.json]
```

| Option | Effet |
| --- | --- |
| `IMAGE` | maquettes (PNG, JPEG, WebP, BMP, GIF) |
| `--colors` | couleurs gardées dans la palette du rapport (défaut 12) |
| `--draft` | écrit le brouillon de tokens |
| `--name` | nom du design system (défaut : tiré du fichier) |
| `--scale` | pixels d'image par pixel CSS pour les mesures (défaut 1 ; 2 pour une maquette exportée en 2x) |
| `--against` | design system fourni (tokens de ds_import.py) : couleurs des maquettes qui s'en écartent, avec le token le plus proche |

Codes de sortie : 0 palette mesurée (et brouillon écrit) ; 1 image illisible, format non reconnu ou tokens --against invalides ; aucun fichier produit.

### `ds_import.py`

Reprend un design system existant (tokens W3C, Style Dictionary ou Tokens Studio avec alias, variables CSS, thème MUI ou Ant Design en JSON ou .ts/.js, tokens de myskills) : valeurs normalisées, tokens rangés par nature, rôles des couleurs tirés des noms, couleurs sans rôle gardées ; écrit des tokens valides marqués source.locked (le design system fourni prime sur les maquettes).

```text
uv run scripts/ds_import.py FICHIER [...] --out design-system.json [--name NOM]
```

| Option | Effet |
| --- | --- |
| `FICHIER` | design system fourni : .json (W3C, Style Dictionary, thème MUI ou antd), .css, .scss, .ts, .js |
| `--out` | fichier de tokens écrit |
| `--name` | nom du design system (défaut : tiré de --out) |

Codes de sortie : 0 design system repris (avertissements possibles : rôles absents, tokens non repris) ; 1 fichier introuvable ou illisible, aucun token, tokens repris invalides ; aucun fichier produit.

### `ds_build.py`

Complète les couleurs (surface, bordure, texte secondaire, texte sur chaque couleur de fond), contrôle les contrastes WCAG 2.1 et propose une teinte qui passe, signale couleurs presque identiques, échelle de tailles irrégulière et espacement hors grille, fait l'inventaire des composants et des couleurs en dur des pages ; écrit variables CSS, tokens W3C, documentation et page de référence, rendue avec --render.

```text
uv run scripts/ds_build.py TOKENS.json [--pages PAGE.json ...] [--out-dir DOSSIER] [--render] | --schema
```

| Option | Effet |
| --- | --- |
| `TOKENS.json` | tokens du design system |
| `--pages` | descriptions de pages de mockup-to-html à inventorier |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--render` | construit et rend la page de référence (mockup-to-html) |
| `--schema` | affiche le schéma JSON des tokens sur une ligne, puis s'arrête |

Codes de sortie : 0 design system écrit (avertissements possibles : contraste insuffisant, couleurs proches, couleurs en dur) ; 1 tokens invalides, page illisible ou couleur absente des tokens ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`mockup-to-html`](mockup-to-html.md) (`page_build.py`, facultatif) : construire et rendre la page de référence (--render).
- Utilise [`mockup-to-html`](mockup-to-html.md) (`ui_analyze.py`, facultatif) : mesurer tailles de texte, espacements et rayons des maquettes pour le brouillon (--draft).
- Passe la main à [`mockup-to-html`](mockup-to-html.md) : reproduire les maquettes en HTML avec ces tokens.
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : la documentation du design system doit être livrée en Word, HTML ou XWiki.
- Passe la main à `utilisateur` : une couleur de la charte du client échoue au contraste : garder la marque ou prendre la teinte proposée.
- Passe la main à `utilisateur` : une maquette s'écarte du design system fourni : prendre le token le plus proche ou demander au client.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **design-system** : Palette tirée de la maquette (rôles), échelles mesurées par ui_analyze.py (rayons, espacements), brouillon de tokens valide, puis design system complet avec inventaire de la page.
- **design-system-controles** : Tokens hors schéma (couleur mal formée, texte manquant, espacement en texte), puis palette pastel : contraste insuffisant avec teinte proposée, couleurs presque identiques, espacement hors grille.
- **design-system-fourni** : Design system du client repris depuis des tokens W3C (alias, rem, rgb), des variables CSS, un thème MUI en .ts et un thème Ant Design : rôles tirés des noms, source verrouillée ; maquette comparée au design system fourni ; thème illisible refusé.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/design-system/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/design-system/contract.json)
