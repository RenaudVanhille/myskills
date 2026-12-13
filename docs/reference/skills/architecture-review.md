<!-- Fichier généré par scripts/build.py depuis skills/architecture-review/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `architecture-review`

[Tous les agents et skills](../README.md)

Revue d'une architecture logicielle ou solution à la manière d'ATAM : scénarios de qualité évalués, risques, points de sensibilité, compromis et décisions, contrôle mécanique de la structure (cycles, base partagée, couches, chaîne synchrone, dépendance externe, point unique de défaillance) et de la traçabilité des exigences, avis calculé. Peut comparer le code à l'architecture avec graphify (analyse locale) et intégrer les piliers Well-Architected d'une option cloud. À utiliser pour revoir, auditer ou valider une architecture, une option retenue ou un dossier d'architecture.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Description JSON de la revue (revue.json) : composants, flux, couches, scénarios de qualité, risques, points de sensibilité, compromis, décisions ; ou les composants et flux d'une option d'architecture-options (source)
- Facultatif : le catalogue d'exigences (exigences.json de requirements-catalog), pour la traçabilité
- Facultatif : la description cloud de la même architecture (schemas/option-&lt;id&gt;.cloud.json), pour les piliers Well-Architected
- Facultatif : le code source, ou le graph.json déjà produit par graphify, pour comparer le code à l'architecture
- Facultatif : accept, les écarts acceptés avec leur raison
- Règles de complétude (scénarios attendus) : references/scenarios-attendus.json, complétées par celles de l'utilisateur (MYSKILLS_REGLES, sinon ~/.myskills/regles.json) et de la mission (references.regles de mission.json), schéma shared/schemas/rules.schema.json
- Facultatif : les principes d'architecture du client, dans la mission (references.principes, liste principes de shared/schemas/rules.schema.json)

## Sorties

- &lt;sujet&gt;.revue.md : avis, synthèse par axe, arbre d'utilité (scénarios de qualité et leur évaluation), constats, risques, points de sensibilité et compromis, décisions, traçabilité des exigences, conformité du code, points à vérifier hors de la description
- Avec --vault : dans le vault, Revues d'architecture/&lt;titre&gt;.md (revue-architecture, avis, evalue), Constats/&lt;titre&gt;/*.md et Risques/&lt;titre&gt;/*.md (porte-sur, issu-de)

## Scripts

### `arch_review.py`

Contrôle une architecture logicielle ou solution décrite en JSON, à la manière d'une revue ATAM : structure (cycles de dépendances synchrones, base partagée, couches, composant pivot, chaîne synchrone longue, dépendance synchrone à un système externe, point unique de défaillance), traçabilité des exigences (exigence indispensable sans composant ni décision, exigence non fonctionnelle sans scénario de qualité), scénarios de qualité (non satisfaits ou à risque sans risque noté, sans mesure, scénario attendu absent selon les règles de complétude : pointe de charge, panne, sinistre, attaque, croissance, incident), décisions et risques ; principes d'architecture du client (references.principes de la mission : composants et flux visés, champs exigés ou interdits) ; avec le découpage de domain-design (domains), les règles DOM- : base partagée entre contextes, flux hors carte des contextes, appel synchrone de l'amont vers l'aval, cycle entre contextes, composant sans contexte, contexte sans composant, contexte éclaté, appels synchrones vers de nombreux contextes, services que la grille de style ne justifie pas ; avec une description cloud, les piliers Well-Architected (wa_check.py de well-architected-review) ; avec le code, dépendances du code absentes de l'architecture et cycles entre composants, à partir du graphe de graphify (skill externe : code analysé en local ; documents, si demandés, lus par le modèle du harness ou un modèle local). Calcule l'avis et écrit &lt;sujet&gt;.revue.md ; avec --vault, verse la revue, ses constats et ses risques dans le vault Obsidian, notes vérifiées contre l'ontologie avant l'écriture ; avec plusieurs dépôts (code.repos, ou ceux de la mission), un graphe par dépôt et les appels entre services lus dans la configuration et les contrats (URL d'un autre service, base de données, canaux AsyncAPI) : appel absent de l'architecture, flux déclaré sans trace, base partagée, dépôt sans composant. Avec --draft, écrit d'abord le brouillon de la description (source, squelettes de scénarios) que le modèle complète et évalue.

```text
uv run scripts/arch_review.py REVUE.json [--out REVUE.revue.md] [--fail-on haute|moyenne|basse|aucune] [--vault VAULT --folder DOSSIER_DU_VAULT] | REVUE.json --draft [--option ID] | --rules | --schema
```

| Option | Effet |
| --- | --- |
| `REVUE.json` | description de la revue |
| `--out` | fichier Markdown (défaut : &lt;sujet&gt;.revue.md) |
| `--fail-on` | code de sortie 1 dès un constat non accepté de cette gravité ou plus (défaut : haute ; aucune : jamais) |
| `--rules` | liste les règles (identifiant, axe, gravité), puis s'arrête |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--vault` | vault Obsidian où écrire aussi la revue, selon son ontologie : une note revue-architecture, une note par constat et par risque, reliées aux notes d'exigence, d'option et d'ADR du workflow |
| `--folder` | dossier des notes dans le vault, celui du workflow (Workflows/&lt;titre&gt;) ; avec --vault |
| `--draft` | écrire le brouillon de la description depuis options.json et le catalogue voisins, sans réécrire un fichier existant : source, un squelette de scénario par exigence non fonctionnelle indispensable ou importante et par scénario attendu |
| `--option` | avec --draft : option revue (défaut : décision, sinon recommandation) |

Codes de sortie : 0 revue écrite, aucun constat non accepté au seuil --fail-on ; 1 description illisible, référence inconnue, graphify manquant ou en échec, note du vault hors ontologie, ou constat non accepté au seuil --fail-on ; sauf erreur, le rapport et &lt;sujet&gt;.revue.md sont tout de même produits.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : valider options.json et en reprendre les composants et les flux de l'option revue.
- Utilise [`well-architected-review`](well-architected-review.md) (`wa_check.py`, facultatif) : piliers Well-Architected de la description cloud (cloud).
- Utilise [`domain-design`](domain-design.md) (`domain_build.py`, facultatif) : valider le découpage en domaines (domains), en reprendre contextes, carte et style recommandé pour les règles DOM-.
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Passe la main à `graphify` : comparer le code à l'architecture : le script lance graphify extract sur code.root, ou sur chaque dépôt de code.repos ou de la mission, en parallèle (--code-only par défaut, ou documents lus par le modèle du harness ou Ollama avec semantic) et lit les graphes.
- Passe la main à [`architecture-options`](architecture-options.md) : un constat demande de changer l'option (composant, flux, écart) : corriger options.json puis relancer.
- Passe la main à [`well-architected-review`](well-architected-review.md) : revue Well-Architected complète d'une architecture cloud, conventions du schéma comprises.
- Passe la main à [`threat-model`](threat-model.md) : analyse des menaces STRIDE de l'architecture revue.
- Passe la main à [`decision-log`](decision-log.md) : dans un workflow : noter les écarts acceptés et soumettre la revue.
- Passe la main à `utilisateur` : un écart est voulu : sa raison va dans accept ; un risque attend un responsable.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **architecture-review** : Revue ATAM d'une option d'architecture-options : structure, traçabilité, scénarios, décisions, risques, piliers Well-Architected de la description cloud, code comparé à l'architecture par le graphe de graphify (graph.json déjà produit), écarts acceptés, avis calculé.
- **architecture-review-vault** : Revue versée au vault du workflow : note revue-architecture liée à l'option, un constat et un risque par note liés aux exigences, conformes à l'ontologie (vault_check --strict), constats disparus retirés à la relance. Tableaux Obsidian Bases du workflow tirés des vues de l'ontologie ; listes de constats avec leur phrase de contexte.
- **architecture-review-risques** : Risques notés et atténués, scénario non satisfait couvert par un risque : comptés dans la synthèse et l'avis selon leur gravité (défavorable), puis acceptés avec leur raison (favorable).
- **architecture-review-erreurs** : Description refusée avec le chemin de chaque erreur ; références inconnues ; graphify absent signalé avec la commande d'installation ; aucun fichier produit.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/architecture-review/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/architecture-review/contract.json)
