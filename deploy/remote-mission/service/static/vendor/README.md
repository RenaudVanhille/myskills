# Bibliothèques du hub, copiées et épinglées

Servies par le hub lui-même (`/_static/...`), jamais par un CDN. Chaque fichier est la copie exacte du
paquet npm publié (archive vérifiée contre l'empreinte `integrity` du registre) ; le cas de test
`mission-distance-hub-interface` vérifie leurs SHA-256 ci-dessous. Pour monter de version : remplacer le
fichier, le nom (version) et l'empreinte ici, dans `lib/hub_pages.py` (ASSETS) et dans le test.

| Fichier | Paquet | Licence | SHA-256 |
|---|---|---|---|
| `htmx-2.0.11.min.js` | [htmx.org](https://htmx.org) 2.0.11, `dist/htmx.min.js` | 0BSD (`LICENSE-htmx.txt`) | `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| `driver-1.14.0.js` | [driver.js](https://driverjs.com) 1.14.0, `dist/driver.js.iife.js` | MIT (`LICENSE-driver.js.txt`) | `9ef0eb2b57694145f881c225e61c988df73c03da36f3b2b176de744c17cf1e0d` |
| `driver-1.14.0.css` | driver.js 1.14.0, `dist/driver.css` | MIT | `9b47907a54c7629054ff09e5fbb7bcd139d672f69efd39df47862f337a3f9a9e` |

Réglages de sécurité (balise `htmx-config` de `lib/hub_pages.py`) : `allowEval` et `allowScriptTags` à
false (aucun eval, aucun script reçu exécuté ; la CSP du hub n'autorise ni `unsafe-eval` ni script en
ligne), `selfRequestsOnly` (requêtes vers le hub seulement), `historyCacheSize` à 0 (aucun contenu de
mission gardé dans le navigateur). Intro.js et Shepherd.js écartés : licence AGPL.
