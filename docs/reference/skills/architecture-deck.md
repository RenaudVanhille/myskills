<!-- Fichier généré par scripts/build.py depuis skills/architecture-deck/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `architecture-deck`

[Tous les agents et skills](../README.md)

Assemble la présentation d'un dossier d'architecture (besoin, exigences, options notées, schémas, décision, couverture) depuis les étapes déjà validées d'un workflow, sans rien rédiger, au format que l'agent externe concepteur-deck convertit en PowerPoint. À utiliser pour présenter un choix d'architecture en PowerPoint à un comité.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Dossier d'un workflow d'architecture aux étapes validées : options.json, exigences.json (et son glossaire), decision.json, PNG des schémas déjà exportés
- Pour une restitution : synthese.json (readout.py, skill architecture-dossier) et, s'ils existent, le chiffrage par parcours &lt;nom&gt;.parcours.json et les totaux &lt;nom&gt;.totaux.json ; les PNG des schémas de la restitution

## Sorties

- presentation.md : présentation du dossier (besoin, options, décision) au format Markdown que l'agent externe concepteur-deck convertit tel quel, schémas exportés compris ; chaque donnée n'y figure qu'une fois ; avec --readout, le support de restitution du public de la synthèse (fonctionnel, commercial ou technique), le deck d'options en annexe

## Scripts

### `deck_build.py`

Assemble la présentation du dossier à partir des étapes validées, sans rien demander au modèle : options.json (validé contre le schéma d'options_build.py), le catalogue d'exigences et son glossaire, decision.json, les PNG des schémas déjà exportés. Mêmes scores et contrôles qu'options_build.py ; une diapositive par information (chiffres clés, exigences indispensables, glossaire, notes par critère en graphique, scores, écarts, comparaison, un schéma par option, décision, couverture par l'option retenue, questions ouvertes), le détail dans les notes de l'orateur. Avec --readout synthese.json, le support d'une restitution suit le public de la synthèse : en bref, proposition de valeur, décisions attendues, besoin, solution, bénéfices, schémas du public, coût par parcours, coût complet et retour sur investissement, risques et parades, suite ; le deck d'options passe en annexe (entier pour un public technique, options et décision sinon).

```text
uv run scripts/deck_build.py DOSSIER [--out presentation.md] [--readout synthese.json [--journeys chiffrage.parcours.json] [--totals chiffrage.totaux.json] [--scenario ID]]
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow : options.json, son catalogue d'exigences, decision.json s'il existe, schemas/*.png |
| `--out` | Markdown à écrire (défaut : DOSSIER/presentation.md) |
| `--readout` | synthese.json de readout.py : support de restitution pour son public (angle fonctionnel, commercial ou technique), deck d'options en annexe |
| `--journeys` | avec --readout : &lt;nom&gt;.parcours.json du chiffrage, coût par parcours ; un motif sans fichier est ignoré |
| `--totals` | avec --readout : &lt;nom&gt;.totaux.json du chiffrage, coût complet et retour sur investissement ; un motif sans fichier est ignoré |
| `--scenario` | avec --readout : hypothèse de production montrée (défaut : la première, sans IA) |

Codes de sortie : 0 presentation.md écrit ; 1 options.json, decision.json, catalogue, synthèse, chiffrage par parcours ou totaux illisible ou invalide (erreurs avec leur chemin), gains sans totaux ; aucun fichier écrit.

## Liens avec les autres skills et agents

- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, obligatoire) : mêmes scores, contrôles et schéma d'options.json que la comparaison validée.
- Utilise [`architecture-dossier`](architecture-dossier.md) (`readout.py`, facultatif) : avec --readout : schéma de synthese.json, angle du public, coût complet et retour sur investissement calculés comme dans la synthèse.
- Utilise [`solution-estimate`](solution-estimate.md) (`journeys_view.py`, facultatif) : avec --readout et --journeys : valider le chiffrage par parcours repris dans le support.
- Passe la main à [`markdown-publish`](markdown-publish.md) : faire produire le .pptx de presentation.md par l'agent externe concepteur-deck (pptx_publish.py prépare la demande, puis --check vérifie).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **presentation** : Présentation assemblée depuis les fichiers validés du workflow, puis demande préparée pour l'agent externe concepteur-deck (doublure).

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/architecture-deck/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/architecture-deck/contract.json)
