---
name: sector-reference
description: "Référentiel métier d'un secteur pour une mission : vocabulaire, domaines du SI, exigences souvent oubliées comparées au catalogue du client, pointes de charge et textes applicables avec leur date. Transport de voyageurs fourni ; un autre secteur s'ajoute par un fichier de données. À utiliser quand le client est d'un secteur que l'équipe connaît peu ou pour vérifier que rien du métier ne manque."
---

# sector-reference

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Le référentiel
aide à poser les bonnes questions ; il ne crée pas d'exigence à la place du
client.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Secteur fourni (references/secteurs/) ou fichier de secteur au même format : vocabulaire, domaines, questions du métier, pointes de charge, textes datés ; Facultatif : exigences.json (requirements-catalog) pour repérer les thèmes oubliés.
- **Sorties** : <secteur>.md : questions à poser, thèmes déjà abordés, pointes de charge, textes applicables, domaines, vocabulaire ; <secteur>.termes.json : vocabulaire, au format de readability.py (architecture-dossier) ; <secteur>.pos.json : carte type des domaines, entrée de pos_build.py (urbanization-map).
- **`sector_build.py`** : Contrôle le fichier du secteur, compare les questions du métier au catalogue d'exigences par mots-clés (à poser, ou déjà abordé avec les exigences à relire), signale une exigence retirée, un texte en cours de modification et un référentiel ancien et écrit la fiche, le vocabulaire et la carte type des domaines. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `requirements-catalog` : le client a répondu à une question : l'exigence entre au catalogue avec sa source.
- **Passe la main** au skill `urbanization-map` : la carte type des domaines sert de départ à un POS.
- **Passe la main** au skill `regulatory-compliance` : un texte cité demande une matrice de conformité (accessibilité, NIS2...).
- **Passe la main** au skill `capacity-sizing` : une pointe de charge du secteur s'applique.
- **Passe la main** à l'utilisateur : poser au client les questions restantes.

## 1. Appliquer un secteur

```bash
uv run scripts/sector_build.py --list
uv run scripts/sector_build.py transport-voyageurs --requirements exigences.json --out-dir .
```

Le script écrit la fiche (`<secteur>.md`), le vocabulaire
(`<secteur>.termes.json`, à passer à `--terms` de `readability.py`) et une
carte type des domaines (`<secteur>.pos.json`, entrée de `pos_build.py`).

## 2. Exploiter le rapport

- `to_ask` : thèmes dont aucune exigence ne parle. Écartez ceux qui ne
  concernent pas la mission (« si service ferroviaire »), puis posez les
  autres au client en une fois, ou inscrivez-les en hypothèses. **Une question
  du référentiel n'est pas une exigence du client** : elle n'entre au catalogue
  qu'avec sa réponse et sa source ;
- `covered` : repéré par mots-clés. Lisez l'exigence citée avant de conclure
  qu'elle répond à la question ;
- `warnings` : exigence retirée du catalogue, texte en cours de modification,
  référentiel ancien. Reprenez chaque ligne dans votre réponse ;
- les textes portent une date de relevé. Si le rapport dit qu'il est ancien,
  dites-le et ne citez pas une échéance sans la revérifier. Leur conformité se
  suit dans `regulatory-compliance` ;
- les pointes de charge servent d'entrée à `capacity-sizing`, avec les volumes
  du client.

## 3. Ajouter un secteur

Un secteur est un fichier de données, sans code : `--schema` donne la forme,
`references/secteurs/transport-voyageurs.json` un exemple. Écrivez-le depuis
des sources lues, jamais de mémoire pour les textes et leurs dates, et
essayez-le avec `--file`. Rien de propre à un client n'y entre. Pour le
partager, il se place dans `references/secteurs/`.
