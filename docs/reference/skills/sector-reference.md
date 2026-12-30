<!-- Fichier généré par scripts/build.py depuis skills/sector-reference/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `sector-reference`

[Tous les agents et skills](../README.md)

Référentiel métier d'un secteur pour une mission : vocabulaire, domaines du SI, exigences souvent oubliées comparées au catalogue du client, pointes de charge et textes applicables avec leur date. Transport de voyageurs fourni ; un autre secteur s'ajoute par un fichier de données. À utiliser quand le client est d'un secteur que l'équipe connaît peu ou pour vérifier que rien du métier ne manque.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Secteur fourni (references/secteurs/) ou fichier de secteur au même format : vocabulaire, domaines, questions du métier, pointes de charge, textes datés
- Facultatif : exigences.json (requirements-catalog) pour repérer les thèmes oubliés

## Sorties

- &lt;secteur&gt;.md : questions à poser, thèmes déjà abordés, pointes de charge, textes applicables, domaines, vocabulaire
- &lt;secteur&gt;.termes.json : vocabulaire, au format de readability.py (architecture-dossier)
- &lt;secteur&gt;.pos.json : carte type des domaines, entrée de pos_build.py (urbanization-map)

## Scripts

### `sector_build.py`

Contrôle le fichier du secteur, compare les questions du métier au catalogue d'exigences par mots-clés (à poser, ou déjà abordé avec les exigences à relire), signale une exigence retirée, un texte en cours de modification et un référentiel ancien et écrit la fiche, le vocabulaire et la carte type des domaines.

```text
uv run scripts/sector_build.py --list | SECTEUR [--requirements exigences.json] [--today AAAA-MM-JJ] [--out-dir DOSSIER] [--name NOM] | --file FICHIER.json [...] | --schema
```

| Option | Effet |
| --- | --- |
| `SECTEUR` | identifiant d'un secteur fourni |
| `--list` | secteurs fournis |
| `--file` | votre fichier de secteur, au même format |
| `--requirements` | exigences.json : thèmes du métier comparés au catalogue |
| `--today` | date du jour, pour l'âge du référentiel (défaut : aujourd'hui) |
| `--out-dir` | dossier des fichiers produits (défaut : dossier courant ; depuis donnees/, le .md va à la racine du workflow) |
| `--name` | nom des fichiers produits (défaut : identifiant du secteur) |
| `--schema` | affiche le schéma JSON d'un secteur sur une ligne, puis s'arrête |

Codes de sortie : 0 fiche écrite, ou liste donnée ; référentiel ancien en avertissement ; 1 secteur inconnu, fichier de secteur invalide ou exigences illisibles : aucun fichier produit.

## Liens avec les autres skills et agents

- Passe la main à [`requirements-catalog`](requirements-catalog.md) : le client a répondu à une question : l'exigence entre au catalogue avec sa source.
- Passe la main à [`urbanization-map`](urbanization-map.md) : la carte type des domaines sert de départ à un POS.
- Passe la main à [`regulatory-compliance`](regulatory-compliance.md) : un texte cité demande une matrice de conformité (accessibilité, NIS2...).
- Passe la main à [`capacity-sizing`](capacity-sizing.md) : une pointe de charge du secteur s'applique.
- Passe la main à `utilisateur` : poser au client les questions restantes.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **sector-reference** : Référentiel de secteur : transport de voyageurs comparé au catalogue (exigence retirée non comptée mais signalée, texte en cours de modification signalé), fiche, vocabulaire et carte des domaines ; secteur ajouté par fichier, référentiel ancien signalé ; secteur inconnu, texte cité inconnu, motif illisible et fichier invalide refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/sector-reference/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/sector-reference/contract.json)
