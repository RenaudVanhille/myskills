<!-- Fichier généré par scripts/build.py depuis skills/mockup-to-html/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `mockup-to-html`

[Tous les agents et skills](../README.md)

Reproduit en HTML/CSS des maquettes d'écrans fournies en image (appel d'offres, cahier des charges, capture d'une application) : la page est décrite en JSON court (composants, textes, tokens du design system), le script écrit un HTML sémantique, accessible et responsive, découpe logos et photos dans la maquette, rend la page dans un navigateur local et la compare à la maquette (similarité, zones à reprendre) ; la même description donne la page en Bootstrap, React (MUI, Ant Design), Vue (Vuetify) ou Angular (Angular Material), le découpage en composants et les lots du chiffrage frontend. À utiliser pour transformer une maquette, un wireframe ou une capture d'écran en page HTML, en prototype ou en intégration de référence, ou pour découper et chiffrer un frontend.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Maquettes d'écrans en image (PNG, JPEG, WebP), par exemple tirées d'un appel d'offres par doc-to-markdown
- Description JSON de chaque page (page_build.py --schema) : arbre de composants, textes, tokens
- Facultatif : tokens du design system (design-system, ds_build.py --schema)

## Sorties

- &lt;maquette&gt;.analysis.json : mise en page mesurée (bandes, colonnes, cadres, textes, mesures) ; avec --draft, &lt;maquette&gt;.json : ébauche de description de page
- &lt;nom&gt;.html : page sémantique (header, nav, main, section, footer), accessible, responsive
- &lt;nom&gt;.css : variables CSS des tokens puis styles des composants
- assets/ : zones découpées dans la maquette (logos, photos, illustrations)
- &lt;nom&gt;.render.png : rendu de la page ; &lt;nom&gt;.compare.png : maquette, rendu et écarts côte à côte ; dans le rapport, fidélité bloc par bloc et écarts rattachés aux nœuds
- Avec --target react-mui ou react-antd : &lt;Nom&gt;Page.tsx, theme.ts (tokens, thème de la bibliothèque) et App.tsx ; avec --target vue-vuetify : &lt;Nom&gt;Page.vue, vuetify.ts, tokens.ts, App.vue, main.ts ; avec --target angular-material : &lt;nom&gt;-page.component.ts, .html, .css, tokens.ts, styles.scss ; avec --target bootstrap : vendor/bootstrap-&lt;version&gt;.min.css
- &lt;nom&gt;.ux.md : revue UX et accessibilité (contrôles WCAG sur le rendu, constats par heuristique de Nielsen, triés par gravité)
- decoupage.json, .md, .csv : composants, motifs répétés, écrans et lots du chiffrage frontend ; decoupage.lots.json pour solution-estimate

## Scripts

### `ui_analyze.py`

Mesure la mise en page d'une maquette d'écran, en local et sans modèle téléchargé : bandes (fond, filet), colonnes, cadres (aplats, cadres à bordure, images, rayon), textes avec position, taille de police estimée et couleur par OCR local (Tesseract ; sans lui, mise en page seule, signalé), tailles, espacements et rayons récurrents ; écrit l'analyse et, avec --draft, une ébauche de description de page pour page_build.py (bandes en sections, colonnes en grille ou rangée, cartes, titres, textes exacts, boutons, tokens les plus proches, largeur du conteneur), contrôlée contre son schéma ; un espacement ou une taille sans token proche est signalé avec la valeur à ajouter au design system.

```text
uv run scripts/ui_analyze.py MAQUETTE.png... [--tokens design-system.json] [--draft] [--out-dir DOSSIER] [--scale 2] [--lang fr] [--force]
```

| Option | Effet |
| --- | --- |
| `MAQUETTE.png` | maquettes à analyser (PNG, JPEG, WebP) |
| `--tokens` | design system (ds_build.py --schema) : tokens les plus proches dans l'ébauche ; défaut : valeurs par défaut de design-system |
| `--draft` | écrit aussi &lt;maquette&gt;.json, ébauche de description de page à relire |
| `--out-dir` | dossier des fichiers produits (défaut : celui de la maquette) |
| `--scale` | maquette exportée en 2x : 2 |
| `--lang` | langue des textes pour l'OCR (défaut fr) |
| `--force` | remplace une description &lt;maquette&gt;.json existante |

Codes de sortie : 0 analyse (et ébauche) écrite pour chaque maquette (avertissements possibles : Tesseract absent, couleur ou mesure sans token proche) ; 1 maquette illisible, tokens invalides, description existante sans --force, design-system absent ; rien d'écrit pour la maquette en échec.

### `page_build.py`

Écrit le HTML sémantique et le CSS d'une page décrite par un arbre de composants (27 : section, row, grid, header, card, form, table, tabs, stepper...), contrôle composants, propriétés, variantes, tokens, images locales et zones découpées, accessibilité (h1 unique, niveaux de titres, textes alternatifs, contraste par section) ; rend la page dans un navigateur local réseau coupé, la compare à la maquette bloc par bloc (fidélité : textes présents, position et taille des textes, bandes, cadres, image ; écarts rattachés au nœud de la description, en px CSS, avec le token proche) et en similarité d'image et contrôle le débordement sur mobile. Cibles : HTML, Bootstrap (version fixée, thème tiré des tokens, rendu et comparé de même), React avec MUI ou Ant Design (page TSX, thème et App ; JSX contrôlé), Vue 3 avec Vuetify (composant .vue, thème Vuetify) ou Angular avec Angular Material (composant autonome, styles.scss) ; gabarits contrôlés ; rendu non vérifié pour ces trois familles, la cible HTML sert de référence.

```text
uv run scripts/page_build.py PAGE.json [--out-dir DOSSIER] [--target html|bootstrap|react-mui|react-antd|vue-vuetify|angular-material] [--no-render] [--min-similarity 0.6] [--min-fidelity 0.85] | --schema
```

| Option | Effet |
| --- | --- |
| `PAGE.json` | description de la page |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--target` | html (défaut) ; bootstrap ; react-mui, react-antd (&lt;Nom&gt;Page.tsx, theme.ts, App.tsx) ; vue-vuetify (&lt;Nom&gt;Page.vue, vuetify.ts) ; angular-material (composant autonome, styles.scss) |
| `--no-render` | sans rendu ni comparaison (page non vérifiée, signalé) |
| `--min-similarity` | similarité en dessous de laquelle la page est signalée (défaut 0.6) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--min-fidelity` | fidélité en dessous de laquelle la page est signalée (défaut 0.85) |

Codes de sortie : 0 page écrite (avertissements possibles : fidélité ou similarité faible, accessibilité, rendu non vérifié faute de navigateur, textes non comparés faute de Tesseract) ; 1 description ou tokens invalides, composant, propriété, variante ou token inconnu, ressource externe, zone hors maquette, design-system absent, Bootstrap absent du cache hors ligne, JSX ou gabarit mal formé ; aucun fichier produit.

### `ux_review.py`

Revue UX et accessibilité des pages décrites, sans modèle pour les contrôles : rendu local (Playwright, réseau coupé) de la même description que page_build.py, contraste réel de chaque texte sur son fond (WCAG 1.4.3, AAA 1.4.6), nom accessible des boutons, liens et champs (4.1.2), image sans alt (1.1.1), taille des cibles (2.5.8 avec son exception d'espacement, 44 px en AAA), texte sous 12 px, tableau sans en-tête, langue, zone principale, débordement à 390 px, plus d'un bouton primary ; chaque écart rattaché au nœud de la description. Valide les constats de jugement du modèle (heuristiques de Nielsen h1 à h10 ou a11y, gravité 1 à 4, nœud existant) et écrit &lt;page&gt;.ux.md trié par gravité.

```text
uv run scripts/ux_review.py REVUE.json [--out-dir DOSSIER] [--no-render] | --schema
```

| Option | Effet |
| --- | --- |
| `REVUE.json` | pages revues, niveau visé et constats du modèle (--schema) ; premier passage avec findings vide |
| `--out-dir` | dossier de &lt;page&gt;.ux.md (défaut : celui de la description) |
| `--no-render` | contrôles de la description seuls (bouton primary), sans navigateur |
| `--schema` | affiche le schéma de la revue sur une ligne |

Codes de sortie : 0 revue écrite pour chaque page (écarts et avertissements possibles) ; 1 revue invalide, page illisible ou hors schéma, nœud ou page inconnus ; rien d'écrit pour la page en échec.

### `ui_breakdown.py`

Découpe les écrans décrits en composants (emplois, écrans, variantes, composant de la bibliothèque visée, complexité par règles), repère les motifs répétés (composants composés candidats), classe les écrans, et écrit les lots du chiffrage frontend à trois points au format de solution-estimate (composants, motifs, écrans, lots transverses), contrôlés contre son schéma ; réemploi entre écrans (même structure, écrans semblables, écrans faits de motifs) et motif compté pour un composant ; avec --ux, un lot par constat UX retenu (gravité au moins ux.min_severity, jours par gravité) ; abaques donnés avant le lancement (section frontend de ~/.myskills/abaques.json, de la mission ou de --abaques), sinon par défaut et signalés.

```text
uv run scripts/ui_breakdown.py PAGE [...] [--out decoupage] [--target html|bootstrap|react-mui|react-antd|vue-vuetify|angular-material] [--abaques ABAQUES.json] [--rules REGLES.json] [--component ID] [--ux REVUE.json ...] | --schema
```

| Option | Effet |
| --- | --- |
| `PAGE` | descriptions de pages de page_build.py |
| `--out` | chemin des fichiers produits, sans extension (défaut : decoupage à côté de la première page) |
| `--target` | bibliothèque visée : ses composants comptent pour library_factor de l'abaque |
| `--abaques` | abaques du chiffrage (shared/schemas/abaques.schema.json), après ceux de l'utilisateur et de la mission ; seule la section frontend sert ici |
| `--rules` | règles propres au format de la section frontend des abaques, appliquées en dernier |
| `--component` | composant de l'option d'architecture que les lots réalisent (le front web) |
| `--ux` | revues de ux_review.py (même schéma) : un lot par constat retenu de gravité au moins ux.min_severity |
| `--schema` | affiche le schéma JSON des règles sur une ligne, puis s'arrête |

Codes de sortie : 0 découpage et lots écrits ; 1 page ou règles invalides, lots hors du schéma de solution-estimate ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`design-system`](design-system.md) (`ds_build.py`, obligatoire) : tokens : schéma, valeurs par défaut, couleurs dérivées, variables CSS et contraste.
- Utilise [`solution-estimate`](solution-estimate.md) (`estimate_build.py`, facultatif) : contrôler les lots frontend contre le schéma des lots du chiffrage.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Passe la main à [`design-system`](design-system.md) : les tokens (couleurs, typographie, espacements) ne sont pas encore définis : ds_extract.py --draft depuis les maquettes.
- Passe la main à [`solution-estimate`](solution-estimate.md) : chiffrer le frontend : estimate_build.py --draft --lots decoupage.lots.json.
- Passe la main à [`document-extractor`](../agents/document-extractor.md) : les maquettes sont dans un PDF, un PowerPoint ou un Word : en extraire les images.
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : les pages doivent être livrées dans un document Word ou un site XWiki.
- Passe la main à `utilisateur` : une maquette est ambiguë (état d'un écran, contenu masqué, interaction) : la question à poser.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **maquette-page** : Page décrite en composants, tokens du design system, logo découpé dans la maquette ; sans rendu (cas rapide).
- **maquette-invalide** : Description hors schéma, puis erreurs de composants : propriété non permise, variante, URL externe, zone hors maquette, token inconnu ; aucun fichier.
- **ux-revue** : Revue UX sans navigateur : constats du modèle validés (heuristique, gravité, nœud) et mis en forme ; constats hors schéma et nœud absent refusés, sans fichier.
- **ux-controles** : Contrôles WCAG sur le rendu local : contraste réel d'un texte en dur, deux boutons primary ; page conforme sans écart (muted lisible sur surface).

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/mockup-to-html/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/mockup-to-html/contract.json)
