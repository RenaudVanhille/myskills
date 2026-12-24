# Bibliothèques du hub et de la page des fichiers, copiées et épinglées

Servies par le hub lui-même (`/_static/...`) ou la porte de la session, jamais par un CDN. Chaque fichier est la copie exacte du
paquet npm publié (archive vérifiée contre l'empreinte `integrity` du registre) ; le cas de test
`mission-distance-hub-interface` vérifie leurs SHA-256 ci-dessous. Pour monter de version : remplacer le
fichier, le nom (version) et l'empreinte ici, dans `lib/hub_pages.py` (ASSETS) et dans le test.

| Fichier | Paquet | Licence | SHA-256 |
|---|---|---|---|
| `htmx-2.0.11.min.js` | [htmx.org](https://htmx.org) 2.0.11, `dist/htmx.min.js` | 0BSD (`LICENSE-htmx.txt`) | `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| `driver-1.14.0.js` | [driver.js](https://driverjs.com) 1.14.0, `dist/driver.js.iife.js` | MIT (`LICENSE-driver.js.txt`) | `9ef0eb2b57694145f881c225e61c988df73c03da36f3b2b176de744c17cf1e0d` |
| `driver-1.14.0.css` | driver.js 1.14.0, `dist/driver.css` | MIT | `9b47907a54c7629054ff09e5fbb7bcd139d672f69efd39df47862f337a3f9a9e` |
| `d3-dispatch-3.0.1.min.js` | [d3-dispatch](https://d3js.org/d3-dispatch) 3.0.1, `dist/d3-dispatch.min.js` | ISC (`LICENSE-d3.txt`) | `94b3bbdb6b98dc1325a15762b051013e8253999b0e0436b27d1da17b952ba0af` |
| `d3-timer-3.0.1.min.js` | [d3-timer](https://d3js.org/d3-timer) 3.0.1, `dist/d3-timer.min.js` | ISC (`LICENSE-d3.txt`) | `911ceda305f014b6b53ca68d5c896a9a387da120cfd56a421a2c60cca2fc9b36` |
| `d3-quadtree-3.0.1.min.js` | [d3-quadtree](https://d3js.org/d3-quadtree) 3.0.1, `dist/d3-quadtree.min.js` | ISC (`LICENSE-d3.txt`) | `57e2ad12824ed82893ba447523f2a2fb9beeb9222aafb2c778a9f5b313348b0e` |
| `d3-force-3.0.0.min.js` | [d3-force](https://d3js.org/d3-force) 3.0.0, `dist/d3-force.min.js` | ISC (`LICENSE-d3.txt`) | `1e07b473241328795d5ea9ad479a7bbabd765012fa2ef95633c83b69868dff6b` |

Les quatre fichiers d3 placent les notes de la vue graphe. La porte de la session les sert en un seul fichier
(`/_myskills/static/d3.js`, liste `D3` de `session_entry.py`) ; `mission-distance-vault` vérifie leurs empreintes.

Réglages de sécurité (balise `htmx-config` de `lib/hub_pages.py`) : `allowEval` et `allowScriptTags` à
false (aucun eval, aucun script reçu exécuté ; la CSP du hub n'autorise ni `unsafe-eval` ni script en
ligne), `selfRequestsOnly` (requêtes vers le hub seulement), `historyCacheSize` à 0 (aucun contenu de
mission gardé dans le navigateur). Intro.js et Shepherd.js écartés : licence AGPL.
