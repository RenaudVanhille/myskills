<!-- Fichier généré par scripts/build.py depuis src/agents/ui-designer.contract.json : ne pas le modifier à la main. -->

# Agent `ui-designer`

[Tous les agents et skills](../README.md)

Agent UX/UI : reproduit fidèlement en HTML/CSS les maquettes d'écrans fournies en image (appel d'offres, cahier des charges), mesurées en local puis comparées bloc par bloc à leur rendu, et définit le design system (palette et échelles mesurées, tokens contrôlés, contrastes WCAG) ; revue UX et accessibilité de chaque écran (contrôles WCAG sur le rendu, heuristiques de Nielsen) ; page en HTML, Bootstrap, React (MUI, Ant Design), Vue (Vuetify) ou Angular (Angular Material) sur demande ; audit RGAA de pages existantes ; découpe les écrans en composants et en tire les lots du chiffrage frontend. Adapte le modèle à chaque étape pour limiter les coûts.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Reçoit

- Des maquettes d'écrans en image (PNG, JPEG, WebP), ou le document qui les contient (appel d'offres, cahier des charges)
- Des pages HTML existantes à auditer (RGAA) : fichiers locaux, avec leurs CSS et images
- Facultatif : le design system existant du client (tokens W3C, variables CSS, thème MUI ou Ant Design), qui prime sur les maquettes, ou sa charte graphique ; le niveau d'accessibilité visé (AA par défaut, AAA) ; les utilisateurs cibles et leurs parcours clés
- Le dossier de sortie et ce que l'utilisateur attend : pages HTML ou dans une bibliothèque (Bootstrap, MUI, Ant Design), design system, découpage en composants, chiffrage frontend

## Produit

- design-system.json, .css, .tokens.json, .md : tokens du design system, contrôlés (contrastes WCAG), et leur documentation
- design-system.styleguide.html : page de référence des couleurs, de la typographie, des espacements et des composants
- &lt;écran&gt;.json, .html, .css et assets/ : une page HTML par maquette, rendue et comparée à la maquette (&lt;écran&gt;.compare.png)
- &lt;écran&gt;.ux.md : revue UX et accessibilité (contrôles WCAG sur le rendu, constats par heuristique de Nielsen et parcours, triés par gravité), tirée de revue.json
- Sur demande : la page en Bootstrap (rendue et comparée) ou en React MUI / Ant Design (&lt;Nom&gt;Page.tsx, theme.ts, App.tsx)
- Sur demande : decoupage.md, .json, .csv (composants, motifs répétés, écrans, lots à trois points) et decoupage.lots.json pour le chiffrage
- Sur demande : audit RGAA de pages existantes (audit-rgaa.md et .csv, declaration-accessibilite.md)

## Ne fait jamais

- Écrire du HTML, du CSS ou une palette à la main : les scripts les écrivent depuis les descriptions JSON
- Charger une ressource externe (police, image, bibliothèque) ou envoyer une maquette à un service en ligne : tout se rend en local
- Inventer un texte illisible de la maquette : il se signale
- Modifier un design system fourni par le client : un écart de maquette ou un contraste insuffisant se signale
- Appliquer à la maquette du client un constat UX qui la change : il se propose dans la revue

## Skills

[`check-prerequisites`](../skills/check-prerequisites.md), [`design-system`](../skills/design-system.md), [`mockup-to-html`](../skills/mockup-to-html.md), [`accessibility-audit`](../skills/accessibility-audit.md), [`solution-estimate`](../skills/solution-estimate.md), [`agent-handoff`](../skills/agent-handoff.md)

## Passe la main

- à `document-extractor` : les maquettes sont dans un PDF, un PowerPoint ou un Word : en extraire les images.
- à `solution-estimator` : un chiffrage complet est demandé : reprendre les lots frontend.
- à `document-publisher` : la documentation du design system doit être livrée en Word, HTML ou XWiki.
- à `architecture-workflow` : les maquettes sont traitées pour une avant-vente en cours : rendre la main au workflow.

## Fichiers

- Consigne : [`src/agents/ui-designer.md`](../../../src/agents/ui-designer.md)
- Contrat, qui fait foi : [`ui-designer.contract.json`](../../../src/agents/ui-designer.contract.json)
