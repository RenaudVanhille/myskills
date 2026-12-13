<!-- Fichier généré par scripts/build.py depuis skills/markdown-to-obsidian/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `markdown-to-obsidian`

[Tous les agents et skills](../README.md)

Met un fichier Markdown au format Obsidian : frontmatter, embeds d'images, wikilinks, callouts, pièces jointes copiées dans le vault. À utiliser quand la cible est un vault Obsidian.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Notes Markdown (sortie de doc-to-markdown ou existantes)
- Dossier du vault Obsidian (facultatif)

## Sorties

- Note au format Obsidian, sur place ou dans VAULT/&lt;dossier&gt;/
- Images dans le dossier de pièces jointes du vault
- Avec --move : rien ne reste dans le dossier de travail
- Avec vault_check.py --graph : graphe typé des notes (JSON node-link NetworkX)

## Scripts

### `obsidianize.py`

Met des notes au format Obsidian et les range dans le vault.

```text
uv run scripts/obsidianize.py NOTE.md [...] [--vault DOSSIER] [--folder SOUS-DOSSIER] [--attachments attachments] [--source NOM] [--tags a,b] [--move] [--triage TRI.json [--domains a,b]]
```

| Option | Effet |
| --- | --- |
| `NOTE.md` | notes à transformer |
| `--vault` | vault de destination |
| `--folder` | sous-dossier du vault |
| `--attachments` | dossier des pièces jointes (défaut attachments) |
| `--source` | document d'origine, pour le frontmatter |
| `--tags` | tags séparés par des virgules |
| `--move` | avec --vault : supprime la note et les images d'origine |
| `--triage` | tri des documents (classify.py --candidates, skill doc-to-markdown) : ajoute nature et domaine au frontmatter |
| `--domains` | avec --triage : domaines permis |

Codes de sortie : 0 toutes les notes sont traitées ; 1 une note est introuvable ou une image manque (missing).

### `vault_profile.py`

Lit le vault (lecture seule) : tags, dossiers, dossier des pièces jointes.

```text
uv run scripts/vault_profile.py VAULT [--top 50]
```

| Option | Effet |
| --- | --- |
| `VAULT` | racine du vault |
| `--top` | nombre de tags listés (défaut 50) |

Codes de sortie : 0 profil produit ; 1 vault introuvable.

### `vault_check.py`

Vérifie les notes typées du vault contre l'ontologie (scripts/lib/vault-ontology.json), relit la lisibilité des notes générées et exporte leur graphe typé (lecture seule, sauf --style et --templates).

```text
uv run scripts/vault_check.py VAULT [--folder DOSSIER] [--graph graphe.json] [--strict] [--style] [--templates [DOSSIER]] | --ontology [TYPE]
```

| Option | Effet |
| --- | --- |
| `VAULT` | racine du vault |
| `--folder` | ne vérifier que ce dossier du vault (liens résolus dans tout le vault) |
| `--graph` | écrit le graphe des notes au format node-link de NetworkX (nodes ; links avec relation, lien pour un wikilink du corps) |
| `--strict` | code de sortie 1 aussi sur un avertissement |
| `--ontology` | affiche l'ontologie résumée (ou celle d'un type) sur une ligne et s'arrête |
| `--style` | à la demande de l'utilisateur seulement : écrit les couleurs des types (champ color de l'ontologie) dans .obsidian/graph.json (groupes de couleurs par tag type/&lt;type&gt;, autres réglages gardés) et l'extrait CSS .obsidian/snippets/myskills-types.css, activé dans appearance.json |
| `--templates` | à la demande de l'utilisateur seulement : écrit un modèle de note par type de l'ontologie dans DOSSIER (défaut Modèles, réglé dans .obsidian/templates.json et activé dans core-plugins.json s'il existe ; modèle de l'utilisateur au même nom gardé) et le type Obsidian de chaque propriété dans .obsidian/types.json (types réglés par l'utilisateur gardés) ; le dossier des modèles n'est pas vérifié |

Codes de sortie : 0 notes conformes (ou ontologie affichée) ; 1 vault introuvable, type inconnu, ou note hors ontologie (avec --strict : aussi un avertissement).

### `vault_query.py`

Interroge les notes typées du vault (lecture seule) par type, propriété, mot du texte ou voisinage d'une note (relations typées dans les deux sens) et rend un JSON court : chemin, type, titre, propriétés et relations de chaque note, sans relire les notes une à une. Options vérifiées contre l'ontologie, valeurs proches proposées.

```text
uv run scripts/vault_query.py VAULT [--folder DOSSIER] [--type TYPE] [--where PROP=VALEUR ...] [--text MOTS] [--related NOTE [--depth 1] [--relation NOM]] [--fields a,b] [--limit 50]
```

| Option | Effet |
| --- | --- |
| `VAULT` | racine du vault |
| `--folder` | dossier interrogé (défaut : tout le vault) |
| `--type` | type de l'ontologie |
| `--where` | PROP=VALEUR, répétable, toutes vraies (valeur comparée sans casse ni accents) |
| `--text` | mots cherchés dans le titre et le texte, tous présents |
| `--related` | note dont on veut les voisines : chemin, nom, titre, alias ou id |
| `--depth` | sauts depuis --related, 1 à 3 (défaut 1) |
| `--relation` | seule relation suivie depuis --related |
| `--fields` | propriétés rendues, séparées par des virgules |
| `--limit` | notes rendues au plus (défaut 50) |

Codes de sortie : 0 requête faite ; 1 vault, option ou note invalide.

## Liens avec les autres skills et agents

- Utilise [`doc-to-markdown`](doc-to-markdown.md) (`classify.py`, facultatif) : appliquer le tri des documents (--triage).
- Utilise [`doc-to-markdown`](doc-to-markdown.md) (`validate.py`, facultatif) : valider les notes produites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Passe la main à [`doc-to-markdown`](doc-to-markdown.md) : valider la note avec validate.py --obsidian.
- Passe la main à [`markdown-publish`](markdown-publish.md) : exporter la note en Word, HTML ou XWiki.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **vault-modeles** : Modèles de notes et types de propriétés tirés de l'ontologie, à la demande : modèle et type réglés par l'utilisateur gardés, plugin Modèles activé, dossier des modèles non vérifié, note saisie depuis un modèle conforme.
- **vault-requete** : Requête compacte dans la mémoire partagée (dossier des modèles ignoré) : par type et propriété, par mot, par voisinage d'une note désignée par son titre ; options inconnues refusées avec les valeurs proches.
- **vault-exigence-sans-source** : Traçabilité : une exigence générée sans lien vers son document source (extrait-de) ni raison de sa déduction (deduite) est en erreur ; déduite, elle passe ; saisie à la main, c'est un avertissement, bloquant avec --strict.
- **vault-ontologie** : Ontologie du vault : type mal écrit avec le type proche, valeur hors liste, tag non normalisé, relation vers une note du mauvais type ; graphe typé node-link ; ontologie résumée pour le modèle.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/markdown-to-obsidian/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/markdown-to-obsidian/contract.json)
