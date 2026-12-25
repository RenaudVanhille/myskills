<!-- Fichier généré par scripts/build.py depuis skills/architecture-deck/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `architecture-deck`

[Tous les agents et skills](../README.md)

Assemble la présentation d'un dossier d'architecture (besoin, exigences, options notées, schémas, décision, couverture) depuis les étapes déjà validées d'un workflow, sans rien rédiger, au format que l'agent externe concepteur-deck convertit en PowerPoint. À utiliser pour présenter un choix d'architecture en PowerPoint à un comité.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Dossier d'un workflow d'architecture aux étapes validées : options.json, exigences.json (et son glossaire), decision.json, PNG des schémas déjà exportés
- Pour une restitution : synthese.json (readout.py, skill architecture-dossier) et, s'ils existent, le chiffrage par parcours &lt;nom&gt;.parcours.json et les totaux &lt;nom&gt;.totaux.json ; les PNG des schémas de la restitution
- Pour une soutenance : le dépouillement ao.json (tender-response), les sections memoire/&lt;thème&gt;.md du mémoire technique et, s'il existe, synthese-offre.json (note de l'offre)

## Sorties

- presentation.md : présentation du dossier (besoin, options, décision) au format Markdown que l'agent externe concepteur-deck convertit tel quel, schémas exportés compris ; chaque donnée n'y figure qu'une fois ; avec --readout, le support de restitution du public de la synthèse (fonctionnel, commercial ou technique), le deck d'options en annexe ; avec --tender, le support de soutenance (critères de notation et leur poids, une diapositive par critère noté, note de l'offre en tête, solution en annexe)

## Scripts

### `deck_build.py`

Assemble la présentation du dossier à partir des étapes validées, sans rien demander au modèle : options.json (validé contre le schéma d'options_build.py), le catalogue d'exigences et son glossaire, decision.json, les PNG des schémas déjà exportés. Mêmes scores et contrôles qu'options_build.py ; une diapositive par information (chiffres clés, exigences indispensables, glossaire, notes par critère en graphique, scores, écarts, comparaison, un schéma par option, décision, couverture par l'option retenue, questions ouvertes), le détail dans les notes de l'orateur. Avec --readout synthese.json, le support d'une restitution suit le public de la synthèse : en bref, proposition de valeur, décisions attendues, besoin, solution, bénéfices, schémas du public, coût par parcours, coût complet et retour sur investissement, risques et parades, suite ; le deck d'options passe en annexe (entier pour un public technique, options et décision sinon) ; un dossier sans options.json (migration, urbanisation...) se restitue sans cette annexe, ses propres schémas en annexe pour un public technique. Avec --tender ao.json, c'est le support de soutenance : critères de notation dans l'ordre du règlement avec leur poids, une diapositive par critère noté tirée de memoire/&lt;thème&gt;.md (critère sans section signalé), la note de l'offre en tête avec --readout, la solution (options, schéma, décision, couverture) en annexe.

```text
uv run scripts/deck_build.py DOSSIER [--out presentation.md] [--readout synthese.json [--journeys chiffrage.parcours.json] [--totals chiffrage.totaux.json] [--scenario ID]] [--tender ao.json]
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow : options.json (facultatif avec --readout), son catalogue d'exigences, decision.json s'il existe, schemas/*.png |
| `--out` | Markdown à écrire (défaut : DOSSIER/presentation.md) |
| `--readout` | synthese.json de readout.py : support de restitution pour son public (angle fonctionnel, commercial ou technique), deck d'options en annexe ; un motif sans fichier est ignoré |
| `--journeys` | avec --readout : &lt;nom&gt;.parcours.json du chiffrage, coût par parcours ; un motif sans fichier est ignoré |
| `--totals` | avec --readout : &lt;nom&gt;.totaux.json du chiffrage, coût complet et retour sur investissement ; un motif sans fichier est ignoré |
| `--scenario` | avec --readout : hypothèse de production montrée (défaut : la première, sans IA) |
| `--tender` | ao.json de tender-response : support de soutenance, critères de notation et leur poids, une diapositive par critère noté tirée de memoire/ |

Codes de sortie : 0 presentation.md écrit ; 1 options.json, decision.json, catalogue, synthèse, dépouillement, chiffrage par parcours ou totaux illisible ou invalide (erreurs avec leur chemin), gains sans totaux ; aucun fichier écrit.

## Liens avec les autres skills et agents

- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, obligatoire) : mêmes scores, contrôles et schéma d'options.json que la comparaison validée.
- Utilise [`architecture-dossier`](architecture-dossier.md) (`readout.py`, facultatif) : avec --readout : schéma de synthese.json, angle du public, coût complet et retour sur investissement calculés comme dans la synthèse.
- Utilise [`architecture-dossier`](architecture-dossier.md) (`dossier_build.py`, facultatif) : avec --tender : recaler sur le support les liens des sections du mémoire (memoire/).
- Utilise [`solution-estimate`](solution-estimate.md) (`journeys_view.py`, facultatif) : avec --readout et --journeys : valider le chiffrage par parcours repris dans le support.
- Utilise [`tender-response`](tender-response.md) (`tender_build.py`, facultatif) : avec --tender : valider ao.json (critères, poids, thèmes) contre son schéma.
- Passe la main à [`markdown-publish`](markdown-publish.md) : faire produire le .pptx de presentation.md par l'agent externe concepteur-deck (pptx_publish.py prépare la demande, puis --check vérifie).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **soutenance-criteres** : Support de soutenance d'une avant-vente : note de l'offre (readout.py, angle commercial, coût complet repris du chiffrage) en tête, critères de notation du dépouillement avec leur poids, une diapositive par critère noté tirée de memoire/ (critère sans section signalé), solution en annexe ; sans note de l'offre (motif sans fichier), le support commence aux critères ; liens d'une section recalés sur le support, planning repris à défaut de méthodologie.
- **presentation** : Présentation assemblée depuis les fichiers validés du workflow, puis demande préparée pour l'agent externe concepteur-deck (doublure).
- **restitution-sans-options** : Restitution d'un dossier sans options comparées (migration, urbanisation) : support tiré de la seule synthèse, sans annexe des options, les schémas du dossier en annexe pour un public technique, gabarit technique rempli par migration.md ; sans synthèse, options.json reste obligatoire.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/architecture-deck/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/architecture-deck/contract.json)
