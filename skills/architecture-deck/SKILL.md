---
name: architecture-deck
description: "Assemble la présentation d'un dossier d'architecture (besoin, exigences, options notées, schémas, décision, couverture) depuis les étapes déjà validées d'un workflow, sans rien rédiger, au format que l'agent externe concepteur-deck convertit en PowerPoint. À utiliser pour présenter un choix d'architecture en PowerPoint à un comité."
---

# architecture-deck

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Le script lit
les livrables validés d'`architecture-options` (installé à côté) et ne
demande rien au modèle : une diapositive par information, le détail dans les
notes de l'orateur.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : simple (modèle léger).
- **Entrées** : Dossier d'un workflow d'architecture aux étapes validées : options.json, exigences.json (et son glossaire), decision.json, PNG des schémas déjà exportés ; Pour une restitution : synthese.json (readout.py, skill architecture-dossier) et, s'ils existent, le chiffrage par parcours <nom>.parcours.json et les totaux <nom>.totaux.json ; les PNG des schémas de la restitution ; Pour une soutenance : le dépouillement ao.json (tender-response), les sections memoire/<thème>.md du mémoire technique et, s'il existe, synthese-offre.json (note de l'offre).
- **Sorties** : presentation.md : présentation du dossier (besoin, options, décision) au format Markdown que l'agent externe concepteur-deck convertit tel quel, schémas exportés compris ; chaque donnée n'y figure qu'une fois ; avec --readout, le support de restitution du public de la synthèse (fonctionnel, commercial ou technique), le deck d'options en annexe ; avec --tender, le support de soutenance (critères de notation et leur poids, une diapositive par critère noté, note de l'offre en tête, solution en annexe).
- **`deck_build.py`** : Assemble la présentation du dossier à partir des étapes validées, sans rien demander au modèle : options.json (validé contre le schéma d'options_build.py), le catalogue d'exigences et son glossaire, decision.json, les PNG des schémas déjà exportés. Mêmes scores et contrôles qu'options_build.py ; une diapositive par information (chiffres clés, exigences indispensables, glossaire, notes par critère en graphique, scores, écarts, comparaison, un schéma par option, décision, couverture par l'option retenue, questions ouvertes), le détail dans les notes de l'orateur. Avec --readout synthese.json, le support d'une restitution suit le public de la synthèse : en bref, proposition de valeur, décisions attendues, besoin, solution, bénéfices, schémas du public, coût par parcours, coût complet et retour sur investissement, risques et parades, suite ; le deck d'options passe en annexe (entier pour un public technique, options et décision sinon) ; un dossier sans options.json (migration, urbanisation...) se restitue sans cette annexe, ses propres schémas en annexe pour un public technique. Avec --tender ao.json, c'est le support de soutenance : critères de notation dans l'ordre du règlement avec leur poids, une diapositive par critère noté tirée de memoire/<thème>.md (critère sans section signalé), la note de l'offre en tête avec --readout, la solution (options, schéma, décision, couverture) en annexe. Rapport JSON (0 succès, 1 erreur).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Dépend de** `architecture-options` (`options_build.py`, obligatoire) : mêmes scores, contrôles et schéma d'options.json que la comparaison validée.
- **Dépend de** `architecture-dossier` (`readout.py`, facultatif : sans lui, avertissement) : avec --readout : schéma de synthese.json, angle du public, coût complet et retour sur investissement calculés comme dans la synthèse.
- **Dépend de** `architecture-dossier` (`dossier_build.py`, facultatif : sans lui, avertissement) : avec --tender : recaler sur le support les liens des sections du mémoire (memoire/).
- **Dépend de** `solution-estimate` (`journeys_view.py`, facultatif : sans lui, avertissement) : avec --readout et --journeys : valider le chiffrage par parcours repris dans le support.
- **Dépend de** `tender-response` (`tender_build.py`, facultatif : sans lui, avertissement) : avec --tender : valider ao.json (critères, poids, thèmes) contre son schéma.
- **Passe la main** au skill `markdown-publish` : faire produire le .pptx de presentation.md par l'agent externe concepteur-deck (pptx_publish.py prépare la demande, puis --check vérifie).

## 1. Assembler

Une fois la décision prise et les schémas exportés en PNG :

```bash
uv run scripts/deck_build.py DOSSIER
uv run ../markdown-publish/scripts/pptx_publish.py DOSSIER/presentation.md [--template MARQUE.potx]
# passer le champ handoff du rapport à l'agent concepteur-deck, puis :
uv run ../markdown-publish/scripts/pptx_publish.py --check DOSSIER/presentation.pptx
```

`deck_build.py` écrit `presentation.md` à partir des fichiers validés
(rien à rédiger) ; un schéma non exporté est signalé et sa diapositive
omise. Le `.pptx` est délégué à l'agent externe `concepteur-deck`
(installé à part, mode `convertir`, sur une copie de travail) :
`pptx_publish.py` prépare la demande, puis `--check` vérifie le rendu. N'éditez `presentation.md` que pour
une demande de l'utilisateur ; corrigez sinon la source (`options.json`,
exigences) et relancez.

Pour une restitution, `--readout synthese.json` (skill
`architecture-dossier`) fait le support du public de la synthèse, dans
l'ordre du discours : en bref, proposition de valeur, décisions attendues,
besoin, solution, bénéfices, schémas de `schemas/` de la restitution, coût
(`--journeys`, et `--totals` pour le coût complet et le retour sur
investissement), risques, suite. Le deck d'options passe en annexe : entier
pour l'angle technique, options et décision sinon.

Pour une soutenance d'avant-vente, `--tender donnees/ao.json` range le
support selon le règlement : la note de l'offre en tête (`--readout
donnees/synthese-offre*.json`, si elle existe), les critères de notation et
leur poids, une diapositive par critère noté tirée de `memoire/<thème>.md`
(un critère sans section est signalé), puis la solution en annexe.
