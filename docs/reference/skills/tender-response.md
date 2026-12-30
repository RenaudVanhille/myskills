<!-- Fichier généré par scripts/build.py depuis skills/tender-response/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `tender-response`

[Tous les agents et skills](../README.md)

Prépare la réponse à un appel d'offres à partir du dossier de consultation en Markdown : dépouillement (dates limites, critères de notation et poids, pièces à fournir, format de réponse, clauses à risque, citations vérifiées), matrice de conformité exigence par exigence (Markdown, CSV, Excel), registre des hypothèses, exclusions, prérequis et questions au client avant la date limite, puis contrôle de l'offre avant envoi. Les scripts écrivent les brouillons, le modèle relit et juge. À utiliser en avant-vente, avant le chiffrage et le mémoire technique.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Dossier de consultation (règlement, cahier des charges, bordereau de prix) en Markdown dans sources/ (sortie de doc-to-markdown)
- Description du dépouillement (ao.json) : dates, critères et poids, pièces, format, clauses à risque, chacun avec sa citation ; écrite d'abord par tender_build.py --draft
- Pour la matrice de conformité : exigences.json (requirements-catalog), options.json (architecture-options) et conformite.json (réponse par exigence)
- Pour le registre : registre.json (hypothèses, exclusions, prérequis, questions) ; brouillon tiré d'exigences.json, chiffrage.json et du journal
- Pour la qualification : qualification.json (note et raison par critère de la grille, décision de l'utilisateur) ; facultatif, une grille propre à l'organisation
- Pour le contrôle de l'offre : les livrables de l'offre du dossier (memoire-technique.md, note-offre.md, presentation.md), le dépouillement ao.json, les totaux du chiffrage (&lt;nom&gt;.totaux.json de solution-estimate) et, facultatif, remise.json (fichier de chaque pièce à fournir, hypothèse offerte)
- Pour le jury blanc : jury.json (note, justification, forces citées, faiblesses et améliorations par critère noté), écrite d'abord par jury_review.py --draft depuis ao.json et le mémoire technique assemblé

## Sorties

- ao.md : dépouillement (calendrier et échéances, critères pondérés, pièces à fournir à cocher, format de réponse, clauses à risque par niveau)
- conformite.md, conformite.csv et conformite.xlsx : matrice de conformité (réponse par exigence, justification, composants, source)
- questions-a-envoyer.md : premières questions au client, dès les exigences ; questions-client.md : questions à poser avant la date limite ; registre.md et registre.csv : hypothèses, exclusions, prérequis et réponses du client, à reprendre dans l'offre
- qualification.md : grille notée, note sur 100, recommandation go / no-go et décision, tracée au journal
- controle-offre.md : contrôle de l'offre avant envoi (critères notés traités, montants égaux au chiffrage, dates, liens, restes de brouillon, pièces à fournir, délai de reprise promis sans exigence ni hypothèse ou plus court que celui de la revue), constats triés par gravité avec fichier et ligne ; controle-soutenance.md : même contrôle du seul support
- jury-blanc.md : note technique estimée et atteignable, critères triés par points perdus, forces prouvées par citation, faiblesses, améliorations à faire avant l'envoi

## Scripts

### `tender_build.py`

Dépouille un dossier de consultation : vérifie chaque citation, contrôle les poids des critères (premier niveau sur 100, sous-critères égaux à leur critère), l'ordre des dates et le temps restant avant les dates limites (questions, remise), signale les clauses à risque haut sans note et les éléments des sources repris par aucune entrée ; écrit ao.md ; avec --draft, écrit d'abord la description depuis les sources (dates, tableaux de pondération, listes de pièces, format, clauses).

```text
uv run scripts/tender_build.py ao.json [--out-dir DOSSIER] [--today AAAA-MM-JJ] | ao.json --draft [--sources DOSSIER] | --schema
```

| Option | Effet |
| --- | --- |
| `ao.json` | description du dépouillement ; le dossier sources est relatif à ce fichier |
| `--out-dir` | dossier de ao.md (défaut : celui du .json) |
| `--today` | date du jour pour le temps restant (défaut : aujourd'hui) |
| `--draft` | écrit le brouillon de la description depuis les sources, jamais par-dessus un fichier existant |
| `--sources` | avec --draft : dossier des sources (défaut : sources) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 dépouillement écrit (dates proches, poids incohérents et éléments non repris en avertissements) ; 1 description invalide, citation introuvable, parent ou date invalide ; aucun fichier produit.

### `compliance_build.py`

Construit la matrice de conformité : valide exigences.json et options.json contre le schéma de leur script, exige une réponse par exigence retenue et une justification pour chaque réponse partielle ou non conforme, reprend les composants de l'option pour une réponse conforme, signale une réponse qui contredit les écarts de l'option ; écrit Markdown, CSV et Excel (bibliothèque standard), relit le classeur ; avec --draft, écrit d'abord les réponses tirées des écarts de l'option.

```text
uv run scripts/compliance_build.py conformite.json [--out-dir DOSSIER] | conformite.json --draft [--option ID] | --schema
```

| Option | Effet |
| --- | --- |
| `conformite.json` | réponses par exigence ; exigences.json et options.json relatifs à ce fichier |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--draft` | écrit le brouillon (une réponse par exigence retenue, note de l'écart en indice), jamais par-dessus un fichier existant |
| `--option` | avec --draft : option de la réponse (défaut : décision, sinon recommandation) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 matrice écrite et relue (contradictions avec l'option en avertissements) ; 1 description invalide, exigence sans réponse, justification manquante ou classeur illisible.

### `assumptions.py`

Tient le registre des hypothèses, exclusions, prérequis et questions au client : nature tirée du préfixe, références vérifiées dans exigences.json et ao.json, réponse exigée d'une question répondue, questions à envoyer comptées avant la date limite du dépouillement ; écrit questions-client.md et le registre à reprendre dans l'offre (Markdown, CSV relu) ; avec --draft, écrit d'abord le registre depuis exigences.json, chiffrage.json et le journal.

```text
uv run scripts/assumptions.py registre.json [--out-dir DOSSIER] [--today AAAA-MM-JJ] | registre.json --draft | questions.json --questions [--draft] | --schema
```

| Option | Effet |
| --- | --- |
| `registre.json` | registre ; ao.json et exigences.json relatifs à ce fichier |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--today` | date du jour pour le temps restant (défaut : aujourd'hui) |
| `--draft` | écrit le brouillon depuis les livrables du dossier, jamais par-dessus un fichier existant |
| `--questions` | seulement les questions au client, dès les exigences et sans attendre le chiffrage : écrit questions-a-envoyer.md ; avec --draft, brouillon tiré des exigences, du journal et des clauses à risque haut ; le registre reprend ensuite questions.json |
| `--schema` | affiche le schéma JSON du registre sur une ligne, puis s'arrête |

Codes de sortie : 0 registre et questions écrits (date limite proche ou passée en avertissement) ; 1 registre invalide, nature contraire au préfixe, référence inconnue ou question répondue sans réponse.

### `qualify.py`

Qualifie un appel d'offres sur une grille pondérée (go / no-go) : valide la grille, exige une note de 0 à 5 justifiée par critère, calcule la note sur 100 et la recommandation (seuils de la grille, critère éliminatoire), exige la raison d'une décision contraire, trace la décision au journal du workflow (--log) ; avec --draft, écrit la grille à noter avec les indices du dépouillement.

```text
uv run scripts/qualify.py qualification.json [--out-dir DOSSIER] [--log ETAPE] [--today AAAA-MM-JJ] | qualification.json --draft [--today AAAA-MM-JJ] | --schema
```

| Option | Effet |
| --- | --- |
| `qualification.json` | notes par critère et décision ; grid et ao.json relatifs à ce fichier |
| `--out-dir` | dossier de &lt;nom&gt;.md (défaut : celui du .json) |
| `--log` | trace la décision au journal du workflow du dossier, à cette étape (journal.py log de decision-log) |
| `--today` | date du jour pour les indices (défaut : aujourd'hui) |
| `--draft` | écrit le brouillon (un critère par ligne de la grille, indices du dépouillement), jamais par-dessus un fichier existant |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 qualification écrite (décision absente ou non tracée en avertissement) ; 1 description ou grille invalide, critère non noté ou sans raison, décision contraire sans raison.

### `offer_check.py`

Contrôle la cohérence d'une offre avant envoi, sans modèle : chaque critère noté (hors prix) traité dans le mémoire technique et le support de soutenance, chaque montant cité près d'un mot de coût égal à un total du chiffrage à l'arrondi affiché près ou à un montant donné par l'acheteur (hypothèse offerte vérifiée), aucune date de démarrage ou de livraison avant la remise des offres, date limite passée ou proche, aucun lien local ni wikilien cassé, aucun reste de brouillon (TODO, à compléter), aucune mention interne (provision pour risques, jury blanc, hypothèse de production), chaque pièce à fournir avec son fichier présent et non vide (remise.json) ; écrit controle-offre.md. Rapport JSON (0 succès, 1 erreur ; remise.json validé, `--schema` affiche son JSON Schema).

```text
uv run scripts/offer_check.py DOSSIER [--tender ao.json] [--totals FICHIER ...] [--pieces remise.json] [--out controle-offre.md] [--today AAAA-MM-JJ] [--soutenance] | --schema
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier de la mission ou du workflow (livrables de l'offre à sa racine) |
| `--tender` | dépouillement de tender_build.py (défaut : donnees/ao.json, sinon ao.json) ; sans lui, critères, pièces et dates non contrôlés en avertissement |
| `--totals` | totaux du chiffrage, motifs admis (défaut : donnees/*.totaux.json, *.totaux.json) ; sans eux, montants non contrôlés en avertissement |
| `--pieces` | remise.json : fichiers de chaque pièce à fournir et hypothèse offerte (scenario) (défaut : donnees/remise.json, sinon remise.json) ; sans lui, seul le mémoire technique est cherché |
| `--out` | compte rendu (défaut : DOSSIER/controle-offre.md) |
| `--today` | date du jour pour la date limite de remise (défaut : aujourd'hui) |
| `--soutenance` | ne relit que le support (presentation.md), sans date de remise ni pièces, et écrit controle-soutenance.md |
| `--schema` | affiche le schéma JSON de remise.json sur une ligne, puis s'arrête |

Codes de sortie : 0 offre cohérente (avertissements possibles, dont dépouillement ou livrable absent), controle-offre.md écrit ; 1 entrée invalide (dépouillement, totaux ou remise.json) ou constat bloquant (critère non traité, montant absent du chiffrage, date avant la remise, lien cassé, reste de brouillon, pièce manquante).

### `jury_review.py`

Jury blanc d'une offre : avec --draft, écrit la grille à noter (critères notés les plus fins hors prix, poids, sections du mémoire qui en parlent) ; contrôle chaque critère noté une fois, note dans l'échelle, justification, faiblesse et amélioration sous la note maximale, chaque force citée mot pour mot dans le mémoire (ligne retrouvée) ; calcule la note technique pondérée, les points perdus par critère et la note atteignable avec les améliorations ; écrit jury-blanc.md. Rapport JSON (0 succès, 1 erreur ; notation validée, `--schema` affiche son JSON Schema).

```text
uv run scripts/jury_review.py jury.json [--out jury-blanc.md] | jury.json --draft --tender ao.json --memoire memoire-technique.md [--scale N] | --schema
```

| Option | Effet |
| --- | --- |
| `jury.json` | notation du jury blanc ; tender et memoire relatifs à ce fichier (à la racine du workflow s'il est dans donnees/) |
| `--draft` | écrit la grille à noter, jamais par-dessus un fichier existant |
| `--tender` | avec --draft : dépouillement ao.json |
| `--memoire` | avec --draft : mémoire technique assemblé |
| `--scale` | avec --draft : note maximale par critère (défaut 10) |
| `--out` | compte rendu (défaut : jury-blanc.md à côté du .json, à la racine du workflow s'il est dans donnees/) |
| `--schema` | affiche le schéma JSON de la notation sur une ligne, puis s'arrête |

Codes de sortie : 0 jury blanc écrit (force sans citation pour une bonne note en avertissement), ou grille écrite avec --draft ; 1 notation invalide, critère inconnu, en double ou non noté, note hors échelle, justification, faiblesse ou amélioration manquante, citation introuvable dans le mémoire ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : valider options.json contre son schéma.
- Utilise [`decision-log`](decision-log.md) (`journal.py`, facultatif) : tracer la décision go / no-go au journal du workflow (--log).
- Passe la main à [`doc-to-markdown`](doc-to-markdown.md) : le dossier de consultation n'est pas encore en Markdown.
- Passe la main à [`requirements-catalog`](requirements-catalog.md) : le dépouillement est fait : cataloguer les exigences du cahier des charges.
- Passe la main à [`architecture-dossier`](architecture-dossier.md) : assembler le mémoire technique selon les critères (dossier_build.py --template memoire --tender ao.json).
- Passe la main à [`decision-log`](decision-log.md) : noter les choix (clause acceptée, hypothèse posée, question retirée) et soumettre le livrable à la revue.
- Passe la main à [`ui-designer`](../agents/ui-designer.md) : le dossier de consultation contient des maquettes d'écrans à reproduire en HTML ou un design system à proposer.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **depouillement** : Appel d'offres fictif : brouillon tiré des sources (dates, critères et sous-critères rattachés par leur somme, pièces, format, clauses), jamais réécrit ; dépouillement noté construit avec les jours restants et le budget de pages ; description invalide (valeur proche proposée), citation fausse et parent inconnu refusés.
- **conformite** : Matrice de conformité de l'option A : brouillon tiré des écarts de l'option, réponse partielle refusée sans justification, matrice justifiée en Markdown, CSV et Excel relu ; exigence oubliée, identifiant proche et justification manquante signalés ensemble.
- **registre** : Registre des hypothèses, exclusions, prérequis et questions : brouillon tiré des questions des exigences et du chiffrage ; registre de l'offre avec ses références vérifiées dans exigences.json et ao.json, question à envoyer avant la date limite ; nature contraire au préfixe, référence proche et question répondue sans réponse refusées.
- **avant-vente-donnees** : Fichiers rangés dans donnees/ comme dans le workflow avant-vente, journal à la racine : go / no-go tracé au journal, registre tiré du journal sans les notes internes (qualification) ni une question déjà close, POS du vault lu depuis donnees/options.json ; document ajouté après la lecture signalé par journal.py status, effacé par une reprise.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/tender-response/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/tender-response/contract.json)
