---
name: doc-to-markdown
description: "Convertit un document PDF (y compris scanné, par OCR), DOCX, PPTX, XLSX ou une image en Markdown propre, en local, avec les images extraites dans attachments/ ; une vidéo (atelier, kick-off, présentation, démonstration...) ou un audio en images clés et transcription locale. À utiliser pour extraire le texte, les tableaux, les images ou la parole d'un document ou d'une vidéo vers du Markdown."
---

# doc-to-markdown

Convertit un document en Markdown sans l'envoyer à un service en ligne. Les
chemins `scripts/...` sont relatifs au dossier de ce skill. Les scripts
installent eux-mêmes leurs dépendances via `uv run` ; à défaut, lancez-les avec
`python` après `pip install "markitdown[docx,pptx,xlsx,pdf]" pypdf`.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : simple (modèle léger).
- **Entrées** : Fichiers PDF, DOCX, PPTX, XLSX, XLS, DOC, PPT ; Images PNG, JPG, GIF, BMP, TIFF, WEBP ; Vidéos MP4, MOV, MKV, WEBM, AVI et enregistrements audio MP3, WAV, M4A (traités en local, flux réseau limités aux hôtes identifiés) ; Dossiers.
- **Sorties** : DOSSIER/<nom>.md ; DOSSIER/attachments/<nom>-N.<ext>, liées en relatif depuis le Markdown ; DOSSIER/attachments/<nom>-NN.png : images clés d'une vidéo, à décrire par vision ; DOSSIER/.myskills-tmp/<nom>-pages/page-N.png : pages à transcrire par vision, à supprimer ensuite.
- **`convert.py`** : Convertit les documents en Markdown, en local. Rapport JSON (0 succès, 1 erreur).
- **`video.py`** : Convertit une vidéo ou un audio en Markdown, en local, flux réseau limités aux hôtes identifiés : images clés pour la vision, transcription faster-whisper avec un modèle épinglé du cache. Rapport JSON (0 succès, 1 erreur).
- **`validate.py`** : Vérifie un Markdown converti, ou une note Obsidian avec --obsidian. Rapport JSON (0 succès, 1 erreur).
- **`classify.py`** : Classe des documents (type, domaine, moteur conseillé) sans charger de modèle : par règles, puis avec le tri d'un sous-agent de niveau simple (--candidates écrit les débuts de documents et la consigne, --triage valide et applique le tri rendu). Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `check-prerequisites` (`lib/model_store.py`, obligatoire) : modèles locaux : cache vérifié et flux réseau filtrés (guard_network).
- **Passe la main** au skill `markdown-to-obsidian` : la cible est un vault Obsidian.
- **Passe la main** à l'agent `schema-designer` : un schéma en image doit devenir modifiable.

## 0. Trier un lot (optionnel)

Pour un lot de documents, ou quand l'utilisateur veut connaître le type et le
domaine de chacun, le tri se fait en trois temps, sans modèle à installer :

```bash
uv run scripts/classify.py DOSSIER|DOCUMENT [...] [--domains a,b,c] --candidates tri.candidats.json
# un sous-agent de niveau simple lit tri.candidats.json et écrit tri.tri.json
uv run scripts/convert.py DOSSIER|DOCUMENT [...] --out DOSSIER --triage tri.tri.json [--domains a,b,c]
```

`tri.candidats.json` contient le début de chaque document, les types et les
domaines permis et la consigne : le sous-agent n'a besoin de rien d'autre et
rend `{"<nom>": {"type": ..., "domaine": ..., "tableaux": true|false}}`
(`classify.py --schema`). Le tri est validé avant d'être appliqué : un type
ou un domaine hors liste donne une erreur avec la valeur proche. Le rapport
donne, par fichier, `type` (specification, architecture, procedure,
compte-rendu, presentation, contrat, rapport, autre), `domaine` (liste par
défaut ou `--domains`), `tables` (PDF à tableaux ou colonnes), `engine`
conseillé et `method` (`tri`, ou `regles` pour un document absent du tri).
`classify.py ... --triage tri.tri.json` seul donne ce rapport sans convertir.

## 1. Convertir

```bash
uv run scripts/convert.py DOCUMENT [DOCUMENT ...] --out DOSSIER
```

Le script choisit le moteur (`--engine auto`, par défaut) :

| Document | Moteur | Pourquoi |
| --- | --- | --- |
| DOCX, PPTX, XLSX | MarkItDown | Rapide, garde titres, tableaux et images |
| PDF avec texte | MarkItDown, images extraites à part | Rapide ; MarkItDown ne lit que le texte |
| PDF scanné (pages sans texte) | Docling avec Tesseract | OCR local ; sans Tesseract ou si Docling échoue, MarkItDown et vision |
| Image | Copie dans `attachments/` | Contenu à transcrire par vision (étape 3) |

Un PDF est d'abord inventorié : pages scannées, images notables (hors
petites images et logo répété sur 3 pages ou plus) et pages dessinées en
vectoriel (schéma, calendrier, plan). Le script extrait lui-même les images,
que MarkItDown ignore, et les place sous le texte qui les précède ; une page
dessinée est rendue en PNG dans `attachments/`, avec un marqueur
`<!-- vision -->` et dans `vision_pages`. Ne concluez jamais « aucune image »
d'après le seul texte converti : lisez `images` dans le rapport.

Chaque image extraite d'un document (PDF, Word, PowerPoint), hors icône et
doublon, reçoit un marqueur `<!-- vision -->` et va dans `vision_pages` : son
contenu se lit à l'étape 3. `--no-image-vision` la garde liée sans la lire.

Avec `--triage`, un PDF que le tri dit riche en tableaux ou en colonnes part
aussi sur Docling. Forcez Docling avec `--engine docling` pour un PDF riche en tableaux ou en
colonnes que MarkItDown a mal rendu. Docling (version épinglée) lit ses
modèles de mise en page et de tableaux dans le cache vérifié, préparé une
fois par `doctor.py extraction --prefetch` ; sans eux, repli sur MarkItDown
avec un avertissement qui donne cette commande, jamais de téléchargement.

L'OCR de Docling est toujours Tesseract installé en local (langues `fra`,
`eng`), jamais RapidOCR, son choix par défaut, qui télécharge ses modèles
depuis ModelScope (modelscope.cn). N'appelez pas `docling` ni `markitdown`
directement sur un document : passez par `convert.py`.

### Vidéo ou audio

`convert.py` confie une vidéo (atelier, kick-off, présentation,
démonstration...) ou un audio à
`scripts/video.py`, qu'on peut aussi lancer seul :

```bash
uv run scripts/video.py VIDEO [...] --out DOSSIER [--language fr] [--no-audio]
```

Tout reste sur la machine : le script limite ses flux réseau aux hôtes
identifiés (`model-sources.json`, proxy, machine locale ; tout autre flux est
refusé et listé dans `warnings`) avant tout travail,
garde une image à chaque changement de l'image (diapositive, écran, tableau) (`DOSSIER/attachments/<nom>-NN.png`,
listées dans `vision_pages`) et transcrit la parole avec faster-whisper et le
modèle `whisper-small` du cache local, rangée sous l'image affichée à ce
moment. Le modèle se télécharge une fois, seulement depuis sa source épinglée
(`shared/model-sources.json` : révision et empreintes vérifiées) :
`uv run scripts/doctor.py video --prefetch` (skill `check-prerequisites`), ou
`--models-from DOSSIER` sur une machine sans accès. Sans modèle, le rapport
le dit et seules les images clés sont extraites. Décrivez ensuite chaque
image par vision à l'emplacement du marqueur `<!-- vision -->` (étape 3).
Jamais Docling ni MarkItDown sur une vidéo : ils téléchargeraient des modèles
non épinglés ou enverraient le son à un service en ligne.

Le script écrit `DOSSIER/<nom>.md`, extrait les images dans
`DOSSIER/attachments/` et affiche un rapport JSON par fichier : `engine`,
`pages`, `images`, `needs_vision`, `warnings`, `hints`, `vision_pages` et
`validation`. Lisez-le avant de continuer : il évite de relire tout le
Markdown.

Pour un PDF converti par MarkItDown, le script a déjà réuni les lignes d'un
même paragraphe, recollé les césures et retiré les en-têtes et pieds de page
répétés (à partir de 3 pages). `hints` liste, avec le numéro de ligne, ce
qu'il n'a pas pu trancher : titres probables, mots peut-être coupés.
`--no-clean` garde le texte brut.

Pendant la conversion, la sortie d'erreur montre l'avancement : début et
fin de chaque document, puis toutes les 30 s une ligne par document encore en
cours (étape, temps écoulé). Un document long n'est donc pas bloqué tant que
ces lignes arrivent ; ne relancez pas le script pour autant. `--quiet` les
retire.

Pour relancer sur un lot déjà en partie converti, ajoutez `--skip-existing` :
un Markdown plus récent que son document n'est pas réécrit, les corrections
déjà faites restent.

## 2. Valider

`validation` donne le résultat de `validate.py` sur le Markdown produit :
inutile de le relancer avant d'avoir corrigé. Erreurs (`ok: false`) : image
ou lien introuvable, tableau mal formé, image restée en base64, fichier vide,
images du PDF d'origine absentes du Markdown (« Images manquantes »).
Les avertissements (pas de titre, saut de niveau, en-tête de tableau vide,
contenu à transcrire) se corrigent à l'étape 3. Chaque message donne le
numéro de ligne.

## 3. Corriger

Corrigez le Markdown directement, par éditions ciblées aux lignes signalées,
sans relancer la conversion ni réécrire tout le fichier. Ne supprimez
aucun contenu du document : seuls les en-têtes et pieds de page répétés
peuvent partir. Un passage en double se signale, il ne s'efface pas.

- **Pas de titre** (fréquent sur les PDF) : partez des « titre probable » de
  `hints` et transformez les vrais titres en `#`, `##`, `###`, sans sauter de
  niveau. Inutile de lire tout le document pour cela.
- **Mot peut-être coupé** (`hints`, par exemple « cli ent ») : recollez-le
  s'il s'agit d'un seul mot.
- **En-têtes et pieds de page répétés** restants (document de moins de
  3 pages) : supprimez-les.
- **`needs_vision: true`** ou marqueur `<!-- vision ... -->` : ouvrez
  seulement les images listées dans `vision_pages` (pages déjà rendues en
  PNG, l'image d'origine ou une image extraite), transcrivez le texte utile et
  décrivez ce qu'elle montre en une ou deux phrases, à la place du marqueur. Supprimez ensuite `DOSSIER/.myskills-tmp/`.
  Si le schéma doit rester modifiable, proposez de le recréer (agent
  `schema-designer`).
- **Tableau illisible** : relancez avec `--engine docling` ; sinon
  reconstituez-le à partir du document.

Une fois les corrections faites, relancez `validate.py` jusqu'à zéro erreur :

```bash
uv run scripts/validate.py DOSSIER/<nom>.md --source DOCUMENT.pdf
```

`--source` (PDF d'origine, un Markdown à la fois) compare le Markdown au PDF :
une image ou une page dessinée qu'il ne référence pas est une erreur.

## 4. Rendre compte

Indiquez à l'utilisateur, en quelques lignes : fichiers produits, moteur
utilisé, nombre de pages et d'images, corrections faites et ce qui n'a pas pu
être converti.
