<!-- Fichier généré par scripts/build.py depuis skills/landscape-diagnosis/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `landscape-diagnosis`

[Tous les agents et skills](../README.md)

Diagnostique l'urbanisation d'un système d'information entier à partir de l'inventaire des applications, de leurs flux et de leurs données de référence : doublons, fonctions non couvertes, obsolescence, données sans source de vérité, couplage. Le script calcule les constats, dit quand l'inventaire est trop incomplet pour conclure, puis compare une cible à l'existant palier par palier. À utiliser pour un schéma directeur, une urbanisation ou une rationalisation du SI.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Inventaire des applications du SI (CSV, note Markdown ou POS d'urbanization-map) et, s'il existe, CSV des flux (source, cible, donnees, mode, via)
- Description JSON du SI (landscape_build.py --schema), tirée de l'inventaire par --draft puis complétée
- Pour la cible : description JSON des seuls changements (landscape_target.py --schema)

## Sorties

- &lt;si&gt;.md : ce que l'inventaire permet de conclure, constats URB-01 à URB-09, orientation des applications, données de référence, flux, informations manquantes
- &lt;cible&gt;.md : règles d'urbanisme, paliers, sort de chaque application, constats réglés, restants et nouveaux ; &lt;cible&gt;.csv : le sort de chaque application
- &lt;cible&gt;.waves.json : les paliers, repris par transition-roadmap (waves)
- Avec --pos : le plan d'occupation des sols de l'existant ou de la transformation, à construire avec pos_build.py

## Scripts

### `landscape_build.py`

Avec --draft, tire la description du SI de l'inventaire et du CSV des flux. Sinon contrôle les références et calcule les constats d'urbanisation (doublons, fonctions sans application, socles hors support, données sans source de vérité, modifiées ou rediffusées ailleurs, liens fragiles, flux directs entre zones, couplage), dit pour chaque axe si l'inventaire permet de conclure, et propose une orientation TIME des applications notées.

```text
uv run scripts/landscape_build.py SI.json [--out-dir DOSSIER] [--pos POS.json] [--today AAAA-MM-JJ] | SI.json --draft --from INVENTAIRE [--flows FLUX.csv] [--title TITRE] | --schema
```

| Option | Effet |
| --- | --- |
| `SI.json` | description du SI |
| `--draft` | écrit la description depuis --from (jamais par-dessus un fichier existant) |
| `--from` | avec --draft : inventaire .csv, note .md avec un tableau, ou POS .json |
| `--flows` | avec --draft : CSV ou tableau des flux (source, cible, donnees, mode, via) |
| `--title` | avec --draft : titre |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--pos` | écrit aussi la description du POS de l'existant |
| `--today` | date de référence des fins de support (défaut : aujourd'hui) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 brouillon ou diagnostic écrit (avertissements possibles : valeur illisible, application absente de l'inventaire) ; 1 description invalide, référence inconnue, inventaire illisible ou brouillon déjà présent ; aucun fichier produit.

### `landscape_target.py`

Applique à l'existant les changements de la cible palier par palier (fonctions, flux et données d'une application retirée passent à sa remplaçante), refuse un flux perdu ou un remplaçant qui arrive trop tard, refait le diagnostic à chaque palier, compare à l'existant, contrôle les règles d'urbanisme et écrit le sort de chaque application et les paliers pour la feuille de route.

```text
uv run scripts/landscape_target.py CIBLE.json [--out-dir DOSSIER] [--pos POS.json] [--today AAAA-MM-JJ] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `CIBLE.json` | changements qui mènent à la cible |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--pos` | écrit aussi la description du POS de la transformation (créées, à faire évoluer, à remplacer) |
| `--today` | date de référence des fins de support (défaut : aujourd'hui) |
| `--strict` | code 1 si la cible garde un constat ouvert de gravité haute ou enfreint une règle (les fichiers sont écrits quand même) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 cible écrite (avertissements possibles : choix contraire à l'orientation, inventaire incomplet) ; 1 description invalide, référence inconnue, flux perdu, remplaçant trop tardif : aucun fichier produit ; ou, avec --strict, constat haut ou règle enfreinte.

## Liens avec les autres skills et agents

- Utilise [`urbanization-map`](urbanization-map.md) (`lib/inventory.py`, obligatoire) : lecture de l'inventaire (CSV, note Markdown, POS) avec --draft.
- Passe la main à [`urbanization-map`](urbanization-map.md) : dessiner le POS écrit par --pos (existant ou transformation).
- Passe la main à [`transition-roadmap`](transition-roadmap.md) : dater les paliers de &lt;cible&gt;.waves.json (waves) et ajouter les chantiers transverses.
- Passe la main à [`component-lifecycle`](component-lifecycle.md) : les fins de support manquent alors que les composants et leurs versions sont connus.
- Passe la main à [`migration-assessment`](migration-assessment.md) : la cible change l'hébergement des applications : stratégie 6R et vagues.
- Passe la main à [`domain-design`](domain-design.md) : une application à refondre doit être découpée en domaines.
- Passe la main à `utilisateur` : compléter l'inventaire d'un axe non concluant ; valider les retraits, les sources de vérité et les constats acceptés.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **landscape-diagnosis** : Diagnostic d'un SI : brouillon tiré d'un inventaire CSV et des flux (application absente signalée, brouillon jamais écrasé), constats URB- calculés, inventaire trop pauvre déclaré non concluant ; description et références fautives refusées sans fichier.
- **landscape-target** : SI cible : changements appliqués palier par palier, fonctions, flux et données repris par la remplaçante, constats réglés et restants, règles d'urbanisme contrôlées, POS et paliers repris par la feuille de route ; --strict refuse un constat haut ouvert ; flux perdu et remplaçante trop tardive refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/landscape-diagnosis/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/landscape-diagnosis/contract.json)
