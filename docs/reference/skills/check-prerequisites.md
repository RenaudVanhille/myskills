<!-- Fichier généré par scripts/build.py depuis skills/check-prerequisites/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `check-prerequisites`

[Tous les agents et skills](../README.md)

Vérifie que les outils locaux nécessaires aux skills de myskills sont installés (uv, draw.io Desktop, navigateur, LibreOffice en option) et indique comment installer ceux qui manquent. À utiliser avant une première conversion ou un premier schéma, ou quand une commande est introuvable.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Un groupe : extraction, video, schemas, maquettes, publication, revue ou tout (défaut)
- Facultatif : --prefetch, pour préparer une machine qui travaillera hors ligne
- Facultatif : --models-from DOSSIER, pour copier les modèles locaux depuis un dossier

## Sorties

- Aucun fichier, sauf avec --prefetch : les bibliothèques de rendu et les modèles locaux (groupes extraction et video) dans le cache de myskills

## Scripts

### `doctor.py`

Vérifie les outils locaux et donne la commande d'installation des manquants ; avec --prefetch, remplit le cache des bibliothèques de rendu (version fixée, empreinte vérifiée) pour travailler hors ligne. Avec les groupes extraction (Docling) et video (Whisper), télécharge aussi les modèles locaux depuis leur source épinglée (model-sources.json) : un run n'en télécharge aucun.

```text
uv run scripts/doctor.py [extraction|video|schemas|maquettes|publication|revue|tout] [--prefetch] [--models-from DOSSIER]
```

| Option | Effet |
| --- | --- |
| `GROUPE` | extraction, video, schemas, maquettes, publication, revue ou tout (défaut) |
| `--prefetch` | télécharge Mermaid et Excalidraw dans le cache de myskills et vérifie leur empreinte SHA-512 ; ensuite MYSKILLS_OFFLINE=1 interdit tout téléchargement ; groupes extraction (Docling) et video (Whisper) : modèles de model-sources.json, depuis leur source épinglée, empreinte SHA-256 vérifiée |
| `--models-from` | copie les modèles depuis ce dossier (copie du cache ou fichiers du modèle) au lieu de la source (mêmes empreintes vérifiées) ; implique --prefetch |

Codes de sortie : 0 tous les outils obligatoires sont présents (et le préchargement a réussi) ; 1 au moins un outil obligatoire manque, groupe inconnu, ou préchargement impossible (réseau, empreinte différente).

## Liens avec les autres skills et agents

- Passe la main à `utilisateur` : un outil manque : il l'installe lui-même, rien n'est installé sans son accord.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **prefetch** : Réseau : télécharge Mermaid et Excalidraw, vérifie leur empreinte, puis rend hors ligne.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/check-prerequisites/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/check-prerequisites/contract.json)
