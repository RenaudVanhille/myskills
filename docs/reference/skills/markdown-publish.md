<!-- Fichier généré par scripts/build.py depuis skills/markdown-publish/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `markdown-publish`

[Tous les agents et skills](../README.md)

Transforme un Markdown (ou une note Obsidian) en fichier Word, PDF, HTML ou XWiki, schémas compris, pour SharePoint, Confluence, XWiki ou un envoi par mail, ou en présentation PowerPoint déléguée à l'agent concepteur-deck installé à part. Ne publie rien en ligne. À utiliser pour livrer une documentation hors du dépôt.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Markdown ou notes Obsidian, avec leurs images et schémas sources
- Modèle Word ou gabarit PowerPoint .potx (facultatif)
- Vault Obsidian (facultatif)

## Sorties

- &lt;nom&gt;.docx, &lt;nom&gt;.html, &lt;nom&gt;.xwiki et ses images dans &lt;nom&gt;-xwiki/
- &lt;nom&gt;.pptx, conçu ou converti par l'agent externe concepteur-deck (installé à part), puis vérifié
- En option : PDF, planches PNG des pages à relire dans .myskills-tmp/&lt;nom&gt;-apercu/

## Scripts

### `publish.py`

Produit Word, HTML ou XWiki à partir d'un Markdown, schémas compris, sans rien publier ; refuse d'exporter un livrable d'un workflow en mode hypothèses tant que l'utilisateur n'a pas fait la revue des hypothèses (sauf --draft).

```text
uv run scripts/publish.py DOC.md [...] [--to docx,html,xwiki] [--out DOSSIER] [--reference-doc modele.docx] [--toc] [--pdf] [--preview | --preview-all] [--vault VAULT] [--draft]
```

| Option | Effet |
| --- | --- |
| `DOC.md` | documents à publier |
| `--to` | formats, séparés par des virgules (défaut docx) |
| `--out` | dossier de sortie |
| `--reference-doc` | modèle Word |
| `--toc` | table des matières |
| `--pdf` | docx : PDF en plus (LibreOffice) |
| `--preview` | docx : planches PNG des seules pages à relire (images, tableaux, titre en bas de page) |
| `--preview-all` | docx : aperçu PNG de chaque page |
| `--vault` | vault Obsidian, pour retrouver les pièces jointes |
| `--draft` | exporter quand même un brouillon interne : sans lui, un Markdown d'un workflow en mode hypothèses (workflow.json du dossier ou d'un parent, skill decision-log) dont la revue des hypothèses n'est pas faite est refusé |

Codes de sortie : 0 tous les documents sont produits ; 1 au moins un document a échoué.

### `pptx_publish.py`

Délègue la présentation PowerPoint à l'agent externe concepteur-deck, installé à part et appelé par son seul contrat d'interface. Sans --check, vérifie les sources (images en PNG, JPEG ou SVG, textes alternatifs, consignes de visuel connues), écrit en mode convertir la copie de travail dans .myskills-tmp/, trouve l'agent et donne dans le rapport la demande à lui passer (message de passage validé contre le contrat). Avec --check, après l'agent : rouvre le .pptx (diapositives, images, textes alternatifs), valide l'état de relecture contre le contrat, compare le Markdown relu, compte les points [à compléter] et retire les copies .before-*.

```text
uv run scripts/pptx_publish.py SOURCE.md [SOURCE...] [--out NOM.pptx] [--mode convertir|concevoir] [--objective TEXTE] [--audience technique|"non technique"] [--trame NOM] [--template MARQUE.potx] [--lang fr|en] [--slides N] [--draft] | uv run scripts/pptx_publish.py --check NOM.pptx [--source DECK.md]
```

| Option | Effet |
| --- | --- |
| `SOURCE` | mode convertir : un Markdown complet aux conventions du contrat (front matter, un titre #, une section ## par diapositive, consigne &lt;!-- slide: KIND --&gt;) ; mode concevoir : les sources du deck (Markdown, JSON, PDF...) |
| `--out` | présentation à produire (défaut : la première source en .pptx) ; en mode concevoir, l'agent écrit le Markdown du deck à côté, sous le même nom en .md |
| `--mode` | convertir (défaut) : rendu du Markdown tel quel ; concevoir : l'agent choisit la trame et rédige le deck |
| `--objective` | décision ou action que le deck doit obtenir, et de qui |
| `--audience` | technique ou non technique (défaut) |
| `--trame` | trame de l'agent (propale, copil, diagnostic, schema-directeur, comite-archi, cadrage, retex) |
| `--template` | gabarit .potx de la marque ; sinon celui que choisit le skill de rendu (dossier .md2pptx/ du projet, gabarit par défaut) |
| `--lang` | langue du deck (défaut : celle des sources) |
| `--slides` | taille cible en diapositives |
| `--check` | vérifier la présentation rendue par l'agent |
| `--source` | avec --check : Markdown du deck, s'il n'est ni dans .myskills-tmp/ ni à côté du .pptx |
| `--draft` | préparer quand même un brouillon interne (avertissement au lieu d'une erreur) pour une source d'un workflow en mode hypothèses pas encore confirmé |

Codes de sortie : 0 demande prête (sans --check) ou présentation vérifiée (--check) ; 1 source, image, trame ou gabarit invalide, agent concepteur-deck introuvable (avec la consigne d'installation), relecture inachevée, état de relecture non conforme ou présentation incohérente.

### `make_reference.py`

Régénère references/modele.docx aux couleurs de la charte.

```text
uv run scripts/make_reference.py [--out references/modele.docx]
```

Codes de sortie : 0 modèle écrit ; 1 Pandoc ou LibreOffice en échec : aucun modèle écrit.

## Liens avec les autres skills et agents

- Utilise [`diagram-export`](diagram-export.md) (`export.py`, obligatoire) : exporter en image les schémas cités par le Markdown (sources .drawio, .excalidraw, .mmd, .c4).
- Passe la main à [`diagram-export`](diagram-export.md) : exporter les schémas (automatique).
- Passe la main à `concepteur-deck` : concevoir ou convertir le .pptx : pptx_publish.py prépare la demande, l'agent appelant la lui passe, pptx_publish.py --check vérifie le résultat.
- Passe la main à `utilisateur` : importer les fichiers dans SharePoint, Confluence ou XWiki, ou présenter le .pptx.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **publish-html** : Télécharge Pandoc (pypandoc_binary) au premier lancement.
- **pptx-externe** : Présentation déléguée à l'agent externe concepteur-deck, remplacé par une doublure qui respecte son contrat (fixtures/concepteur-deck-stub) : demande préparée en mode convertir puis concevoir ; agent absent, schéma source, consigne inconnue, fichier non Markdown, gabarit absent, trame inconnue et Markdown du deck sur une source refusés ; rendu vérifié, relecture inachevée et présentation absente refusées.
- **modele-word** : Régénère le modèle Word aux couleurs de la charte (Pandoc téléchargé par pypandoc_binary, d'où --slow) dans un dossier de test, sans toucher au modèle livré.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/markdown-publish/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/markdown-publish/contract.json)
