# Prérequis et modèles locaux

Pour toute personne qui prépare un poste, connecté ou non. Seul uv est
indispensable ; le reste dépend de ce que vous faites.

## Prérequis par usage

Seul [uv](https://docs.astral.sh/uv/) est indispensable partout (sous Windows :
`winget install astral-sh.uv`). Le reste dépend de ce que vous faites. Les
bibliothèques Python (MarkItDown, Docling, Pandoc, Playwright, PyAV,
faster-whisper...) sont fournies par uv au premier lancement : il
n'y a rien à installer pour elles. La colonne « Vérifier » lance le skill
`check-prerequisites` (`uv run skills/check-prerequisites/scripts/doctor.py GROUPE`),
qui dit ce qui manque et donne la commande d'installation.

| Usage | À installer | Facultatif | Vérifier |
| --- | --- | --- | --- |
| Traiter des documents Office (DOCX, PPTX, XLSX, Outlook) | rien de plus | — | `extraction` |
| Traiter des PDF | les modèles de Docling, une fois : `doctor.py extraction --prefetch` (sans eux, MarkItDown seul) | Tesseract, pour l'OCR local des PDF scannés : `winget install UB-Mannheim.TesseractOCR` (macOS `brew install tesseract tesseract-lang`, Linux `apt install tesseract-ocr tesseract-ocr-fra`) ; sans lui, les pages scannées passent à la vision du modèle | `extraction` |
| Images (captures, photos de tableau blanc) | rien : lues par la vision du modèle | — | — |
| Vidéo ou audio (atelier, kick-off, réunion, présentation) | le modèle de transcription, une fois : `doctor.py video --prefetch` (sur une machine sans accès à la source : `--models-from DOSSIER`) | — | `video` |
| Schémas draw.io, POS du SI, cloud (`.drawio` et `.drawio.png`) | [draw.io Desktop](https://github.com/jgraph/drawio-desktop/releases) (`winget install JGraph.Draw`) et un navigateur : Edge suffit sous Windows, sinon `uvx playwright install chromium` | — | `schemas` |
| Schémas Mermaid, Excalidraw | un navigateur (voir ci-dessus) | `doctor.py schemas --prefetch` pour travailler hors ligne | `schemas` |
| Schémas C4 (LikeC4) | [Node.js](https://nodejs.org/) (`winget install OpenJS.NodeJS.LTS`) | `npm install -g likec4`, plus rapide et nécessaire hors ligne | `schemas` |
| Publier en Word, HTML, XWiki | rien de plus (Pandoc est fourni) | [LibreOffice](https://www.libreoffice.org/download/), pour le PDF et la relecture visuelle des `.docx` | `publication` |
| Publier en PowerPoint | l'agent externe `concepteur-deck` (installé avec le skill `markdown-to-pptx` du projet powerpoint-skill) | — | `publication` |
| Maquettes vers HTML, design system | un navigateur (voir schémas) | Tesseract (textes des maquettes : ébauche et comparaison) ; Bootstrap dans le cache pour travailler hors ligne : `doctor.py maquettes --prefetch` | `maquettes` |
| Revue d'architecture avec comparaison au code | rien de plus | le skill externe `graphify` (analyse locale du code) | `revue` |
| Avant-vente, exigences, chiffrage, revues, matrices Excel | rien de plus | — | — |

`doctor.py` sans groupe vérifie tout. Rien ne s'installe sans votre accord :
le script donne seulement les commandes.

## Modèles et téléchargements

Un run ne doit rien télécharger : tout ce qui suit s'installe à l'avance,
une fois, sur une machine connectée. Les modèles se copient ensuite comme des
dossiers sur une machine sans réseau. Pendant un run, un script lit ses
modèles dans le cache vérifié et n'en télécharge aucun ; s'il en manque un,
il se replie (MarkItDown, règles) ou s'arrête, en donnant la commande
ci-dessous. De plus, il filtre ses flux réseau : seuls les hôtes de
`shared/model-sources.json` sont joignables, tout autre flux est refusé et
signalé dans le rapport.

| Élément | Taille | Source | Installer à l'avance | Pendant le run |
| --- | --- | --- | --- | --- |
| Modèle de transcription `whisper-small` (vidéo, audio) | ~480 Mo | Hugging Face `Systran/faster-whisper-small`, commit et SHA-256 épinglés dans `model-sources.json` | `doctor.py video --prefetch`, ou `--models-from DOSSIER` depuis une copie | lu dans le cache seulement ; sans modèle, images clés sans transcription |
| Modèles Docling : mise en page (`docling-layout-heron`) et tableaux (`docling-tableformer`) | ~0,4 Go | Hugging Face, dépôts de `docling-project`, commit et SHA-256 épinglés pour Docling 2.144.0 (version épinglée elle aussi) | `doctor.py extraction --prefetch`, ou `--models-from DOSSIER` | lus dans le cache seulement (`--artifacts-path`, Hugging Face hors ligne) ; sans eux, MarkItDown et un avertissement |
| Langues Tesseract `fra` et `eng` | ~30 Mo | paquet système | avec Tesseract (tableau ci-dessus) | rien |
| Bibliothèques Python, Docling (~2 Go), Pandoc | — | PyPI, par uv | lancer une fois chaque script utile, connecté (`uv run SCRIPT --help`) | lues dans le cache de uv |
| Navigateur pour les rendus (schémas, pages HTML des maquettes) | ~150 Mo | Edge déjà installé, sinon Playwright | `uvx playwright install chromium` | réseau coupé ; les pages n'utilisent que les polices installées sur le poste |
| Mermaid et Excalidraw | ~5 Mo | npm, version et SHA-512 épinglées | `doctor.py schemas --prefetch` | avec `MYSKILLS_OFFLINE=1`, rien n'est téléchargé |
| Bootstrap (pages `--target bootstrap`) | ~1 Mo | npm, version et SHA-512 épinglées | `doctor.py maquettes --prefetch` | avec `MYSKILLS_OFFLINE=1`, rien n'est téléchargé |
| LikeC4 | ~100 Mo | npm | `npm install -g likec4` | sinon téléchargé par `npx` |

Pour un poste sans réseau : préparez un poste connecté
(`doctor.py tout --prefetch`, puis un premier lancement de chaque script
utile pour le cache de uv), copiez le cache de myskills
(`%LOCALAPPDATA%\myskills`, sinon `~/.cache/myskills`) et celui de uv, puis
`doctor.py tout --models-from <copie>/models` sur le poste cible.
`MYSKILLS_OFFLINE=1` et `UV_OFFLINE=1` y interdisent ensuite tout
téléchargement.

