<!-- Fichier généré par scripts/build.py depuis skills/process-diagram/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `process-diagram`

[Tous les agents et skills](../README.md)

Dessine un processus métier en couloirs (notation BPMN, swimlanes) : qui fait quoi, dans quel ordre, avec les décisions, les attentes, les passages de main et les points de douleur, en draw.io et PNG, avec sa fiche Markdown. À utiliser pour décrire un processus existant ou cible, un parcours de traitement entre services, un logigramme avec acteurs, à partir d'un atelier, d'une procédure ou d'un cahier des charges, pour un public métier ou technique. Pas pour une séquence d'appels entre systèmes (mermaid-diagram) ni pour une cartographie du SI (urbanization-map).

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief (kind processus) : public et destination
- Description JSON du processus : title, lanes (acteurs), steps (début, tâches, décisions, attentes, fins), flows (enchaînements et conditions)

## Sorties

- &lt;sujet&gt;.drawio : processus en couloirs (notation BPMN), XML clair, à côté de sa description &lt;sujet&gt;.json
- &lt;sujet&gt;.processus.md : fiche du processus (synthèse, acteurs, déroulé numéroté, points de douleur)
- Avec --export : &lt;sujet&gt;.drawio.png ou .svg

## Scripts

### `process_build.py`

Contrôle un processus métier (étape inaccessible, impasse, boucle sans sortie, décision sans libellé, référence inconnue), le met en page en couloirs (un par acteur, de gauche à droite), écrit le .drawio aux couleurs de la charte et sa fiche Markdown, puis le vérifie avec check_drawio.py du skill drawio-diagram s'il est installé.

```text
uv run scripts/process_build.py PROCESSUS.json [--out PROCESSUS.drawio] [--export png|svg] | --schema
```

| Option | Effet |
| --- | --- |
| `PROCESSUS.json` | description du processus |
| `--out` | fichier .drawio (défaut : même nom) ; la fiche .processus.md est écrite à côté |
| `--export` | png ou svg : exporte aussi l'image avec diagram-export, dans le même appel |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 processus dessiné sans erreur ; 1 description invalide, processus incohérent ou erreur ; rien n'est écrit si le processus est incohérent.

## Liens avec les autres skills et agents

- Utilise [`drawio-diagram`](drawio-diagram.md) (`check_drawio.py`, facultatif) : vérifier le .drawio produit.
- Utilise [`diagram-export`](diagram-export.md) (`export.py`, facultatif) : exporter l'image dans le même appel (--export).
- Passe la main à [`diagram-export`](diagram-export.md) : exporter en PDF ou relire l'image.
- Passe la main à [`drawio-diagram`](drawio-diagram.md) : retoucher le .drawio à la main.
- Passe la main à [`mermaid-diagram`](mermaid-diagram.md) : le processus va dans un Markdown ou Obsidian sans couloirs : organigramme Mermaid.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **processus** : Processus métier en couloirs : contrôle, mise en page, fiche Markdown, retour en arrière reconnu ; le brief d'un processus mène à ce skill.
- **processus-erreurs** : Processus invalide ou incohérent : rien n'est écrit, erreurs avec le chemin et le nom proche.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/process-diagram/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/process-diagram/contract.json)
