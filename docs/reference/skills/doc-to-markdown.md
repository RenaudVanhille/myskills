<!-- Fichier généré par scripts/build.py depuis skills/doc-to-markdown/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `doc-to-markdown`

[Tous les agents et skills](../README.md)

Convertit un document PDF (y compris scanné, par OCR), DOCX, PPTX, XLSX ou une image en Markdown propre, en local, avec les images extraites dans attachments/ ; une vidéo (atelier, kick-off, présentation, démonstration...) ou un audio en images clés et transcription locale. À utiliser pour extraire le texte, les tableaux, les images ou la parole d'un document ou d'une vidéo vers du Markdown.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Fichiers PDF, DOCX, PPTX, XLSX, XLS, DOC, PPT
- Images PNG, JPG, GIF, BMP, TIFF, WEBP
- Vidéos MP4, MOV, MKV, WEBM, AVI et enregistrements audio MP3, WAV, M4A (traités en local, flux réseau limités aux hôtes identifiés)
- Dossiers

## Sorties

- DOSSIER/&lt;nom&gt;.md
- DOSSIER/attachments/&lt;nom&gt;-N.&lt;ext&gt;, liées en relatif depuis le Markdown
- DOSSIER/attachments/&lt;nom&gt;-NN.png : images clés d'une vidéo, à décrire par vision
- DOSSIER/.myskills-tmp/&lt;nom&gt;-pages/page-N.png : pages à transcrire par vision, à supprimer ensuite

## Scripts

### `convert.py`

Convertit les documents en Markdown, en local.

```text
uv run scripts/convert.py FICHIER|DOSSIER [...] [--out DOSSIER] [--engine auto|markitdown|docling] [--triage TRI.json [--domains a,b]] [--no-clean] [--no-image-vision] [--skip-existing] [--jobs N] [--language fr] [--quiet]
```

| Option | Effet |
| --- | --- |
| `FICHIER|DOSSIER` | documents à convertir ; un dossier donne ses documents convertibles, sous-dossiers compris ; deux documents de même nom donnent &lt;nom&gt;-&lt;extension&gt;.md ; une vidéo ou un audio passe par video.py |
| `--out` | dossier de sortie (défaut : dossier courant) |
| `--engine` | moteur ; un PDF est d'abord inventorié (pages scannées, images, pages dessinées en vectoriel) : MarkItDown n'en lisant que le texte, ses images sont extraites et ses pages dessinées rendues en PNG à part ; auto choisit Docling pour un PDF scanné (version épinglée, modèles lus dans le cache vérifié : doctor.py extraction --prefetch ; sans eux, repli sur MarkItDown) |
| `--triage` | tri des documents rendu par un sous-agent de niveau simple (classify.py --candidates) : type et domaine dans le rapport, Docling pour un PDF à tableaux |
| `--domains` | avec --triage : domaines permis |
| `--no-clean` | ne pas nettoyer le texte des PDF |
| `--no-image-vision` | ne pas confier à la vision les images extraites d'un document : sans elle, chaque image notable (hors icône, doublon) reçoit un marqueur &lt;!-- vision --&gt; et va dans vision_pages, pour que l'agent en transcrive le texte et décrive ce qu'elle montre |
| `--skip-existing` | ne pas reconvertir un document dont le Markdown est plus récent (garde les corrections) |
| `--jobs` | documents convertis en même temps (défaut : jusqu'à 4 ; Docling, un à la fois) |
| `--language` | vidéo ou audio : langue parlée (fr, en...) ; défaut : détectée |
| `--quiet` | ne pas afficher l'avancement ; sans elle, la sortie d'erreur donne le début et la fin de chaque document, puis toutes les 30 s une ligne par document encore en cours (étape, temps écoulé) |

Codes de sortie : 0 tous les fichiers sont convertis ; 1 au moins un fichier a échoué (error dans son résultat, repris dans errors).

### `video.py`

Convertit une vidéo ou un audio en Markdown, en local, flux réseau limités aux hôtes identifiés : images clés pour la vision, transcription faster-whisper avec un modèle épinglé du cache.

```text
uv run scripts/video.py FICHIER [...] [--out DOSSIER] [--language fr] [--model whisper-small] [--no-audio] [--interval 1.0] [--threshold 0.06] [--max-frames 40]
```

| Option | Effet |
| --- | --- |
| `FICHIER` | vidéos ou enregistrements audio |
| `--out` | dossier de sortie (défaut : dossier courant) |
| `--language` | langue parlée ; défaut : détectée |
| `--model` | modèle de model-sources.json (défaut : whisper-small) |
| `--no-audio` | images clés seulement |
| `--interval` | secondes entre deux images comparées |
| `--threshold` | écart moyen (0 à 1) qui fait garder une image |
| `--max-frames` | images clés au plus par vidéo |

Codes de sortie : 0 tous les fichiers sont convertis (sans modèle : images clés seules, avec avertissement) ; 1 fichier introuvable ou illisible, audio sans modèle, modèle inconnu.

### `validate.py`

Vérifie un Markdown converti, ou une note Obsidian avec --obsidian.

```text
uv run scripts/validate.py FICHIER.md [...] [--obsidian] [--vault DOSSIER] [--source DOCUMENT.pdf] [--quiet]
```

| Option | Effet |
| --- | --- |
| `FICHIER.md` | Markdown à vérifier |
| `--obsidian` | vérifie aussi frontmatter, embeds et wikilinks |
| `--vault` | racine du vault |
| `--source` | PDF d'origine d'un seul Markdown : erreur si le PDF a des images notables ou des pages dessinées en vectoriel que le Markdown ne référence pas (convert.py le fait pour chaque PDF) |
| `--quiet` | ne lister que les fichiers avec une erreur ou un avertissement |

Codes de sortie : 0 aucune erreur ; 1 au moins un fichier a une erreur ; --source avec plusieurs Markdown ou document introuvable.

### `classify.py`

Classe des documents (type, domaine, moteur conseillé) sans charger de modèle : par règles, puis avec le tri d'un sous-agent de niveau simple (--candidates écrit les débuts de documents et la consigne, --triage valide et applique le tri rendu).

```text
uv run scripts/classify.py FICHIER|DOSSIER [...] [--domains a,b] [--candidates FICHIER] [--triage FICHIER] | --schema
```

| Option | Effet |
| --- | --- |
| `FICHIER|DOSSIER` | documents ou dossiers |
| `--domains` | domaines possibles : a,b ou a:description,b:description |
| `--candidates` | écrit le début des documents non triés, les types et domaines permis et la consigne, pour un sous-agent de niveau simple |
| `--triage` | tri rendu par ce sous-agent, validé avant tout travail ; clé : nom du document (ou son nom sans extension) |
| `--schema` | affiche le schéma JSON du tri sur une ligne, puis s'arrête |

Codes de sortie : 0 tous les fichiers sont classés ; 1 tri invalide ou au moins un fichier en échec.

## Liens avec les autres skills et agents

- Utilise [`check-prerequisites`](check-prerequisites.md) (`lib/model_store.py`, obligatoire) : modèles locaux : cache vérifié et flux réseau filtrés (guard_network).
- Passe la main à [`markdown-to-obsidian`](markdown-to-obsidian.md) : la cible est un vault Obsidian.
- Passe la main à [`schema-designer`](../agents/schema-designer.md) : un schéma en image doit devenir modifiable.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **pdf-images** : PDF à texte sélectionnable avec un schéma en image, un logo répété sur chaque page et une page dessinée en vectoriel (calendrier) : MarkItDown ne lit que le texte, convert.py extrait l'image sous le texte qui la précède, ignore le logo, rend la page dessinée pour la vision ; validate.py --source refuse un Markdown sans ces images.
- **pdf-scanne** : Sans Docling (MarkItDown imposé) : vérifie la détection du scan et les pages à transcrire par la vision.
- **video-images-cles** : Vidéo (3 écrans successifs) par convert.py puis video.py (flux réseau filtrés), une image clé par écran pour la vision ; sans modèle Whisper dans le cache (MYSKILLS_MODELS vide), pas de transcription et un avertissement.
- **video-transcription** : Modèle whisper-small téléchargé depuis sa source épinglée (empreintes vérifiées), puis vidéo transcrite avec les flux réseau filtrés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/doc-to-markdown/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/doc-to-markdown/contract.json)
