<!-- Fichier généré par scripts/build.py depuis skills/architecture-dossier/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `architecture-dossier`

[Tous les agents et skills](../README.md)

Assemble le dossier d'architecture technique (DAT) d'un projet à partir des livrables validés d'un workflow : synthèse, exigences, options, décision (ADR), schémas, revue d'architecture, menaces, Well-Architected, chiffrage et journal, selon un gabarit de sections. Signale les pièces manquantes et vérifie les liens. À utiliser pour préparer un comité d'architecture ou livrer le dossier d'un projet.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Dossier d'un workflow d'architecture (livrables validés : exigences.md, options.md, ADR, schémas PNG, revue, menaces, Well-Architected, chiffrage, journal)
- synthese.md : la synthèse pour le comité, seule pièce écrite pour le dossier
- Facultatif : un gabarit de sections (JSON) propre à l'organisation
- Pour actions.py : les revues déjà produites du dossier (*.wa.md, *.threats.md, *.aipd.md, reglementaire.md, revue.md) ; facultatif, l'affectation (responsable, échéance) en JSON
- Pour un mémoire technique : le dépouillement ao.json (tender-response) et les sections écrites dans memoire/ (gabarit memoire)
- Pour une restitution : synthese.json (besoin, solution, bénéfices reliés aux exigences, coût et délai sourcés, trois risques au plus, décisions attendues), le catalogue exigences.json et, s'il existe, le chiffrage par parcours &lt;nom&gt;.parcours.json ; facultatif, termes.json (sigles et jargon propres au projet)

## Sorties

- dossier-architecture.md : DAT en un seul Markdown (sommaire, sections numérotées, pièces reprises, schémas intégrés, annexes), liens vérifiés
- plan-actions.md et plan-actions.csv : plan d'actions unique, dédoublonné et priorisé, tiré des revues (CSV importable dans Jira ou Azure DevOps)
- memoire-technique.md : mémoire technique dans l'ordre des critères de notation, chaque critère rappelé, couverture et pages contrôlées
- synthese.md : synthèse d'une page pour un client, un PO ou un BA (décisions attendues, besoin, solution, bénéfices liés aux exigences, coût par parcours, risques, suite) ; glossaire.md : sigles et termes techniques rencontrés avec leur définition ; rapport de lisibilité (phrases longues, score, sigles sans définition, jargon)

## Scripts

### `dossier_build.py`

Assemble le DAT d'un dossier de workflow selon un gabarit de sections : pièces Markdown reprises (frontmatter et titre retirés, titres décalés, liens recalés), images intégrées, fichiers listés en annexe ; signale chaque section obligatoire sans pièce avec la commande qui la produit ; relit le dossier produit et vérifie chaque lien et chaque image ; avec --tender, assemble un mémoire technique dans l'ordre des critères de notation, rappelle chaque critère et son poids, contrôle la couverture des critères et le budget de pages.

```text
uv run scripts/dossier_build.py DOSSIER [--template GABARIT.json] [--out dossier-architecture.md] [--title TITRE] [--tender ao.json] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow |
| `--template` | gabarit des sections : fichier JSON, ou nom d'un gabarit livré (dat par défaut ; avis : avis d'architecture sur un dossier reçu ; conformite : dossier de conformité, menaces, RGPD et hébergement ; migration : dossier de migration ; urbanisation : schéma directeur du SI ; cadrage : dossier de cadrage d'un projet ; memoire : mémoire technique d'une réponse à appel d'offres ; documentation : synthèse, schémas et index d'un lot de documents ; restitution : décision attendue et vue d'ensemble pour les décideurs ; existant : dossier de l'existant, C4 constaté, modèle actuel, revue, découpage et trajectoire ; evolution : dossier d'une évolution, écarts d'exigences et de contrat, options, décision et chiffrage du changement) |
| `--out` | dossier produit (défaut : DOSSIER/dossier-architecture.md) |
| `--title` | titre (défaut : titre du workflow, sinon celui du gabarit) |
| `--tender` | dépouillement ao.json de tender-response : mémoire technique, sections à thème dans l'ordre des critères, critère sans section et dépassement du budget de pages signalés |
| `--strict` | section obligatoire sans pièce (avec --tender : critère sans section, budget de pages dépassé) : erreur, aucun fichier produit |
| `--schema` | affiche le schéma JSON du gabarit sur une ligne, puis s'arrête |

Codes de sortie : 0 dossier produit (sections manquantes et liens cassés en avertissements) ; 1 dossier introuvable, gabarit invalide, ou section obligatoire manquante avec --strict ; aucun fichier produit.

### `actions.py`

Rassemble les points ouverts des revues d'un dossier (constats Well-Architected et de revue d'architecture, risques de la revue, menaces à mesure retenue, risques de l'AIPD à mesure prévue ou résiduel élevé) en un plan d'actions unique : une action par règle ou par mesure (éléments regroupés), priorité P1 à P3 tirée de la gravité, responsable et échéance par défaut ou par clé ; relit le CSV produit.

```text
uv run scripts/actions.py DOSSIER [--assign AFFECTATION.json] [--out plan-actions] [--title TITRE] | --schema
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow (revues cherchées dans ses sous-dossiers) |
| `--assign` | responsable et échéance par défaut (owner, due), ou par clé d'action (actions) |
| `--out` | nom des fichiers produits sans extension (défaut : DOSSIER/plan-actions) |
| `--title` | titre (défaut : titre du workflow, sinon nom du dossier) |
| `--schema` | affiche le schéma JSON de l'affectation sur une ligne, puis s'arrête |

Codes de sortie : 0 plan écrit (menaces encore à analyser et clés inconnues en avertissements) ; 1 dossier introuvable ou affectation invalide ; aucun fichier produit.

### `readout.py`

Met en page la synthèse d'une page d'une restitution depuis synthese.json, selon l'angle tiré du public (fonctionnel, commercial ou technique) : en bref, proposition de valeur (commercial), décisions attendues, besoin, solution, bénéfices reliés aux exigences (identifiants vérifiés et liés), coût et délai sourcés (coût par parcours repris du chiffrage), coût complet et, avec des gains sourcés, gain net, retour sur investissement et délai de retour calculés depuis les totaux du chiffrage, trois risques au plus, prochaines étapes ; relit la page et signale une synthèse de plus d'une page.

```text
uv run scripts/readout.py synthese.json [--out synthese.md] [--requirements exigences.json] [--journeys chiffrage.parcours.json] [--totals chiffrage.totaux.json] [--scenario ID] [--max-words 450] | --schema
```

| Option | Effet |
| --- | --- |
| `synthese.json` | description de la synthèse (--schema pour sa forme) |
| `--out` | synthèse produite (défaut : synthese.md à côté de l'entrée) |
| `--requirements` | catalogue d'exigences (défaut : ../exigences.json, puis exigences.json) : identifiants des bénéfices vérifiés et liés à exigences.md |
| `--journeys` | &lt;nom&gt;.parcours.json de solution-estimate : coût total et par parcours repris du chiffrage ; un motif sans fichier est ignoré |
| `--scenario` | hypothèse de production montrée (défaut : la première, sans IA) |
| `--max-words` | mots au plus pour tenir sur une page (défaut 450), au-delà : avertissement |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--totals` | &lt;nom&gt;.totaux.json de solution-estimate : coût complet (réalisation, fonctionnement mensuel, coût sur l'horizon) repris du chiffrage, et avec gains, retour sur investissement calculé ; un motif sans fichier est ignoré |

Codes de sortie : 0 synthèse produite (page trop longue en avertissement) ; 1 description invalide, exigence inconnue, coût absent sans chiffrage, gains sans coût complet, hypothèse inconnue ; aucun fichier produit.

### `readability.py`

Contrôle la lisibilité de documents Markdown pour un public métier : phrases trop longues (exemples cités), longueur moyenne, score de lisibilité (Flesch adapté au français), sigles employés sans définition et, pour un public métier, mots de jargon avec leur équivalent simple ; un sigle est défini par le dictionnaire livré, un fichier de termes (termes.json ou le glossaire d'exigences.json) ou le texte même ; écrit le glossaire des termes rencontrés et le relit.

```text
uv run scripts/readability.py FICHIER.md... [--terms termes.json]... [--glossary glossaire.md] [--audience PUBLIC | --spec synthese.json] [--max-words 25] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `FICHIER.md` | documents à contrôler ; un motif (parcours*.md) sans fichier est ignoré |
| `--terms` | termes et définitions propres au projet : termes.json (--schema), ou exigences.json (son glossaire) ; répétable ; motif sans fichier ignoré |
| `--glossary` | glossaire Markdown des termes rencontrés et définis |
| `--audience` | public : metier (défaut), mixte, direction, commercial : jargon et lecture difficile signalés ; technique, comite : sigles et phrases longues seulement |
| `--max-words` | mots au plus par phrase (défaut 25) |
| `--strict` | sigle sans définition : erreur, aucun glossaire produit |
| `--schema` | affiche le schéma JSON du fichier de termes sur une ligne, puis s'arrête |
| `--spec` | synthese.json de readout.py : public lu dans son champ audience (motif sans fichier ignoré) ; --audience l'emporte |

Codes de sortie : 0 documents contrôlés (phrases longues, jargon, sigles sans définition en avertissements) ; 1 aucun document, fichier introuvable, termes invalides, ou sigle sans définition avec --strict.

## Liens avec les autres skills et agents

- Utilise [`tender-response`](tender-response.md) (`tender_build.py`, facultatif) : valider ao.json contre son schéma.
- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json (identifiants des bénéfices, glossaire du projet) contre son schéma.
- Utilise [`solution-estimate`](solution-estimate.md) (`journeys_view.py`, facultatif) : valider le chiffrage par parcours repris dans la synthèse contre son schéma.
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : le dossier doit être livré en Word, PDF, HTML ou XWiki.
- Passe la main à [`decision-log`](decision-log.md) : le dossier est un livrable d'étape : le soumettre à la revue (journal.py submit).
- Passe la main à `utilisateur` : une section obligatoire manque : produire la pièce, ou l'écarter du gabarit avec sa raison.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **dossier-dat** : DAT assemblé depuis les livrables d'un workflow : synthèse écrite, exigences et options construites par leurs scripts, ADR, schéma intégré ; titres décalés, liens recalés, sections facultatives absentes omises, sections obligatoires toutes présentes. Dimensionnement et exploitation repris, livrable sans section nommé dans unused.
- **dossier-erreurs** : Gabarit refusé avec le chemin et la valeur proche ; section obligatoire manquante signalée avec la commande qui la produit, erreur sans fichier avec --strict.
- **restitution-lisible** : Restitution pour un client, un PO ou un BA : synthèse d'une page mise en page depuis synthese.json (décisions attendues, bénéfices liés aux exigences, coût par parcours repris du chiffrage, du plus cher au moins cher), lots par parcours servis dans parcours.md, puis glossaire tiré du dictionnaire, du glossaire des exigences et de termes.json ; jargon, phrase longue et sigle sans définition signalés.
- **restitution-angles** : Angles de restitution tirés du public de synthese.json : commercial (proposition de valeur, coût complet repris de &lt;nom&gt;.totaux.json du chiffrage, gain net, retour sur investissement et délai de retour calculés, support et gabarit commerciaux) et technique (deck d'options entier en annexe, gabarit technique) ; gains sans coût complet refusés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/architecture-dossier/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/architecture-dossier/contract.json)
