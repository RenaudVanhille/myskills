---
name: landscape-diagnosis
description: "Diagnostique l'urbanisation d'un système d'information entier à partir de l'inventaire des applications, de leurs flux et de leurs données de référence : doublons, fonctions non couvertes, obsolescence, données sans source de vérité, couplage. Le script calcule les constats, dit quand l'inventaire est trop incomplet pour conclure, puis compare une cible à l'existant palier par palier. À utiliser pour un schéma directeur, une urbanisation ou une rationalisation du SI."
---

# landscape-diagnosis

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Vous
complétez l'inventaire et décidez de la cible ; les scripts calculent les
constats, l'effet de la cible et les paliers.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : complexe (modèle puissant).
- **Entrées** : Inventaire des applications du SI (CSV, note Markdown ou POS d'urbanization-map) et, s'il existe, CSV des flux (source, cible, donnees, mode, via) ; Description JSON du SI (landscape_build.py --schema), tirée de l'inventaire par --draft puis complétée ; Pour la cible : description JSON des seuls changements (landscape_target.py --schema).
- **Sorties** : <si>.md : ce que l'inventaire permet de conclure, constats URB-01 à URB-09, orientation des applications, données de référence, flux, informations manquantes ; <cible>.md : règles d'urbanisme, paliers, sort de chaque application, constats réglés, restants et nouveaux ; <cible>.csv : le sort de chaque application ; <cible>.waves.json : les paliers, repris par transition-roadmap (waves) ; Avec --pos : le plan d'occupation des sols de l'existant ou de la transformation, à construire avec pos_build.py.
- **`landscape_build.py`** : Avec --draft, tire la description du SI de l'inventaire et du CSV des flux. Sinon contrôle les références et calcule les constats d'urbanisation (doublons, fonctions sans application, socles hors support, données sans source de vérité, modifiées ou rediffusées ailleurs, liens fragiles, flux directs entre zones, couplage), dit pour chaque axe si l'inventaire permet de conclure, et propose une orientation TIME des applications notées. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **`landscape_target.py`** : Applique à l'existant les changements de la cible palier par palier (fonctions, flux et données d'une application retirée passent à sa remplaçante), refuse un flux perdu ou un remplaçant qui arrive trop tard, refait le diagnostic à chaque palier, compare à l'existant, contrôle les règles d'urbanisme et écrit le sort de chaque application et les paliers pour la feuille de route. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `urbanization-map` (`lib/inventory.py`, obligatoire) : lecture de l'inventaire (CSV, note Markdown, POS) avec --draft.
- **Passe la main** au skill `urbanization-map` : dessiner le POS écrit par --pos (existant ou transformation).
- **Passe la main** au skill `transition-roadmap` : dater les paliers de <cible>.waves.json (waves) et ajouter les chantiers transverses.
- **Passe la main** au skill `component-lifecycle` : les fins de support manquent alors que les composants et leurs versions sont connus.
- **Passe la main** au skill `migration-assessment` : la cible change l'hébergement des applications : stratégie 6R et vagues.
- **Passe la main** au skill `domain-design` : une application à refondre doit être découpée en domaines.
- **Passe la main** à l'utilisateur : compléter l'inventaire d'un axe non concluant ; valider les retraits, les sources de vérité et les constats acceptés.

## 1. Décrire l'existant

```bash
uv run scripts/landscape_build.py si.json --draft --from inventaire.csv [--flows flux.csv] --title "SI de ..."
```

L'inventaire est un CSV, une note Markdown avec un tableau, ou un POS
d'`urbanization-map` ; seule la colonne `application` est obligatoire.
Colonnes reprises si elles existent : zone, quartier, ilot, statut,
propriétaire, criticité, technologie, fin de support, utilisateurs, coût
annuel, fonctions, adéquation métier et état technique (1 à 4), référence
pour (données dont l'application fait foi), plateforme d'échange. Les flux :
source, cible, données, mode, via.

Complétez ensuite `si.json` (`--schema` donne sa forme) depuis les documents :

- `functions` : ce que le SI doit savoir faire, **y compris les fonctions
  qu'aucune application n'assure**, reliées aux `objectives` ; dites d'où
  vient la liste dans `functions_source` (référentiel métier, atelier) : tirée
  du seul inventaire, elle ne peut pas montrer un manque ;
- `data` : les données partagées, `master` (l'application qui fait foi) et
  `writers` (celles qui la modifient) ;
- `flows` : qui envoie quoi à qui, `mode`, et `via` pour une plateforme
  d'échange (application marquée `exchange`).

Une information absente reste absente : le script la compte. N'inventez ni
date, ni note, ni source de vérité.

## 2. Diagnostiquer

```bash
uv run scripts/landscape_build.py si.json [--pos schemas/pos-existant.json]
```

| Règle | Constat |
| --- | --- |
| URB-01 | fonction assurée par plusieurs applications |
| URB-02 | fonction sans application |
| URB-03 | socle hors support, ou avant l'horizon (`horizon`) |
| URB-04 | donnée sans application qui fait foi |
| URB-05 | donnée modifiée hors de l'application qui fait foi |
| URB-06 | donnée rediffusée depuis une copie |
| URB-07 | base partagée ou ressaisie entre deux applications |
| URB-08 | flux directs entre zones, sans plateforme d'échange |
| URB-09 | application reliée à trop d'autres (`max_links`) |

Lisez `axes` avant les constats. Un axe `non-concluant` (moins de 50 % de
l'inventaire renseigné) ou `partiel` (moins de 80 %) ne permet pas de dire
« pas de doublon » ou « pas d'obsolescence » : dites-le à l'utilisateur et
demandez en une fois ce que `missing` compte le plus. Un doublon voulu
(deux pays, deux métiers) se met dans `accepted` avec la raison de
l'utilisateur. Ne relisez pas `si.md`.

## 3. Décrire la cible

`cible.json` ne contient que les changements, chacun à un palier (`step`) :

```json
{"title": "SI 2030", "base": "si.json",
 "steps": [{"step": 1, "name": "Socle d'échange"}, {"step": 2, "name": "CRM unique"}],
 "principles": [{"id": "RU-01", "rule": "Une donnée n'est modifiée que dans l'application qui fait foi", "checks": ["URB-04", "URB-05"]}],
 "add": [{"app": {"id": "ESB", "name": "Plateforme d'échange", "zone": "Échanges", "exchange": true}, "step": 1, "why": "Remplace les liens directs", "effort": "L", "risk": "moyen"}],
 "retire": [{"app": "APP-04", "replaced_by": "APP-02", "step": 2, "why": "Doublon du CRM", "effort": "M", "risk": "moyen"}],
 "masters": [{"data": "DON-01", "app": "APP-02", "step": 2}],
 "flows_change": [{"flows": "inter-zones", "via": "ESB", "mode": "messages"}]}
```

`replaced_by` transmet fonctions, flux et données ; `change` modifie une
application gardée. Un changement de flux ou de source de vérité sans
`step` arrive au dernier palier.

```bash
uv run scripts/landscape_target.py cible.json [--pos schemas/pos-cible.json] [--strict]
```

Corrigez jusqu'à zéro erreur. `high` et `broken_rules` sont ce que la cible
laisse ouvert : ajoutez le changement qui manque, ou faites accepter le
constat (`accepted`). Chaque avertissement « à justifier » contredit
l'orientation du diagnostic : expliquez-le dans `why`. Les gains de coût ne
portent que sur les applications au coût connu (`costed`).

## 4. Suite

`pos_build.py` (`urbanization-map`) dessine les POS, `roadmap_build.py`
(`transition-roadmap`) date les paliers de `cible.waves.json`.
