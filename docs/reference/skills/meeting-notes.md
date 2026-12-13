<!-- Fichier généré par scripts/build.py depuis skills/meeting-notes/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `meeting-notes`

[Tous les agents et skills](../README.md)

Compte rendu d'une réunion (atelier, kick-off, comité, entretien, soutenance) tiré de sa transcription ou de ses notes : participants, décisions, actions avec porteur et échéance, questions ouvertes et exigences entendues, chacune avec sa citation exacte vérifiée par script dans la transcription. Écrit le compte rendu Markdown, source directe du catalogue d'exigences et du vault, et le CSV des actions importable dans Jira ou Azure DevOps. À utiliser pour un compte rendu, un relevé de décisions, la synthèse d'un atelier ou d'une vidéo de réunion.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- La transcription ou les notes d'une réunion en Markdown (doc-to-markdown : vidéo transcrite en local, document, notes)
- Description JSON du compte rendu (notes_build.py --schema) : participants, décisions, actions, questions ouvertes, exigences entendues, avec leurs citations exactes

## Sorties

- &lt;nom&gt;.md : compte rendu daté (participants, ordre du jour, synthèse, décisions, actions, questions, exigences entendues, citations), utilisable comme source de requirements-catalog
- &lt;nom&gt;.actions.csv : une ligne par action (séparateur ;), importable dans Jira ou Azure DevOps

## Scripts

### `notes_build.py`

Contrôle la description du compte rendu (identifiants uniques D-, A-, Q-, X-, échéance pas avant la réunion, porteur parmi les participants), retrouve chaque citation dans la transcription (casse, accents et espaces ignorés), écrit le compte rendu Markdown et le CSV des actions, puis relit le CSV.

```text
uv run scripts/notes_build.py CR.json [--out CHEMIN.md] | --schema
```

| Option | Effet |
| --- | --- |
| `CR.json` | description du compte rendu |
| `--out` | compte rendu Markdown (défaut : &lt;description&gt;.md ; dans un workflow, sources/&lt;nom&gt;.md) |
| `--schema` | affiche le schéma de la description sur une ligne |

Codes de sortie : 0 compte rendu et CSV écrits et relus (avertissements possibles : porteur hors participants, action sans échéance, décision sans citation) ; 1 description invalide, identifiant en double ou mal formé, échéance avant la réunion, citation introuvable, source illisible ; aucun fichier produit.

## Liens avec les autres skills et agents

- Passe la main à [`requirements-catalog`](requirements-catalog.md) : le compte rendu porte des exigences : il rejoint sources/ et req_build.py le reprend.
- Passe la main à [`decision-log`](decision-log.md) : dans un workflow, chaque décision du compte rendu se trace au journal (journal.py log --kind decision).
- Passe la main à [`markdown-to-obsidian`](markdown-to-obsidian.md) : le compte rendu va dans le vault Obsidian.
- Passe la main à [`doc-to-markdown`](doc-to-markdown.md) : la réunion n'est encore qu'une vidéo, un enregistrement ou un document : la transcrire d'abord, en local.
- Passe la main à `utilisateur` : une décision ou un porteur n'est pas clair dans la transcription : la question à poser.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **compte-rendu** : Compte rendu d'atelier : citations retrouvées dans la transcription (casse et accents ignorés), excusés, CSV des actions relu ; identifiant mal formé ou en double, échéance avant la réunion, citation inventée et clé inconnue refusés sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/meeting-notes/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/meeting-notes/contract.json)
