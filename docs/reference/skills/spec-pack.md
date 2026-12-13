<!-- Fichier généré par scripts/build.py depuis skills/spec-pack/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `spec-pack`

[Tous les agents et skills](../README.md)

Extrait d'une mission (exigences, option d'architecture retenue, domaines, modèle de données, API, plan de recette, design system, maquettes et revue UX) un dossier de spécifications autonome en Markdown : fonctionnel, UX, architecture, tests, livraison et un index de traçabilité, sans format propre à un outil, prêt pour le développement assisté par IA (BMAD, Spec Kit, Kiro, Copilot ou une équipe). Le dossier ne garde aucun lien ni trace de la mission : il se copie ou se transmet seul. À utiliser pour passer du cadrage ou de l'avant-vente au développement, ou quand l'utilisateur demande des spécifications, un PRD, des stories ou un dossier à donner à un agent de développement.

**Niveau** : simple (travail mécanique, modèle léger).

## Entrées

- Le dossier d'un workflow ou d'une mission : exigences.json (obligatoire) et, s'ils existent, options.json, decision.json, domaines.json, modele.json, api.json, recette.json, registre.json, design-system.json, pages/*.json avec leurs maquettes et les maquettes HTML produites (pages/*.html, .css, assets/, code de la bibliothèque visée), revue-ux.json, decoupage.json, &lt;nom&gt;.ia.json (coût IA du développement, solution-estimate)
- Facultatif : specs.json, ce que la mission ne dit pas (vision, problème, utilisateurs, parcours, hors-périmètre, indicateurs de succès, regroupement en fonctionnalités, frameworks et versions)
- Facultatif : le dossier où écrire les spécifications (--out, défaut DOSSIER/specs)

## Sorties

- Un dossier de spécifications autonome, en Markdown, sans format propre à un outil de développement IA (utilisable avec BMAD, Spec Kit, Kiro, Copilot ou une équipe) : README.md (index, conventions d'identifiants, traçabilité exigence, composants, cas, story), fonctionnel.md (vision, utilisateurs, parcours, glossaire, FR-n avec critères d'acceptation, périmètre, indicateurs, questions, hypothèses), ux.md (identité visuelle et tokens, écrans, maquettes HTML et code, composants, accessibilité, constats UX), architecture.md (architecture validée seule : décisions AD-n, alternatives du cadrage réduites à une ligne, pile technique et versions, composants et flux en Mermaid avec les schémas de l'option retenue, modèle de données complet en Mermaid et image, interfaces, NFR-n, risques), tests.md (stratégie, cas de recette, vérification des NFR, couverture), livraison.md (lots et stories S-n.m, ordre, dépendances, définition de terminé, coût IA du développement repris du chiffrage s'il existe) ; chaque document ouvre sur un frontmatter YAML pour les agents (type, description, audience, language, status, defines : identifiants dont il est la source, covers : exigences traitées, related : documents cités)
- Pièces citées copiées dans annexes/ (ni options.md ni ADR, schémas de la seule option retenue), maquettes HTML au complet copiées dans maquettes/, liens recalés sur les copies ; aucun lien ni trace de la mission ou du vault (ni noms de ses pièces, ni chemins de la machine) : le dossier se copie ou se transmet seul ; empreintes des documents gardées dans .spec-pack.json de la mission
- Rapport : documents écrits, gardés ou inchangés, compteurs, pièces absentes, suite

## Scripts

### `spec_pack.py`

Extrait d'une mission un dossier de spécifications autonome pour le développement assisté par IA, quel que soit l'outil : valide chaque pièce contre le schéma du skill qui l'a produite, renumérote les exigences (FR-n, NFR-n) en gardant l'identifiant d'origine, les regroupe en fonctionnalités, reprend la seule option décidée (sinon recommandée, signalée) en décisions d'architecture, sans les alternatives du cadrage ni leurs schémas, dresse la pile technique (specs.json, bibliothèque d'interface des maquettes, technologie et version des composants d'options.json), écrit l'UX depuis le design system, les pages et la revue UX, les cas de recette en critères d'acceptation, un lot par fonctionnalité et une story par exigence ; relit le tout avant d'écrire (chaque exigence dans son document, chaque FR sa story et sa ligne de couverture, aucun lien hors du dossier ni chemin de la machine : liens des copies recalés, notes du vault et wikilinks réduits à leur texte, lien sortant refusé) ; ne remplace pas un document modifié depuis le dernier export sans --force ; --check contrôle un dossier copié ailleurs.

```text
uv run scripts/spec_pack.py [DOSSIER] [--out DOSSIER_DES_SPECS] [--file specs.json] [--option ID] [--force] | --check DOSSIER_DES_SPECS | --schema
```

| Option | Effet |
| --- | --- |
| `DOSSIER` | dossier du workflow ou de la mission (défaut : le dossier courant) |
| `--out` | dossier des spécifications (défaut : DOSSIER/specs) ; les pièces citées y sont copiées dans annexes/, les maquettes HTML dans maquettes/ |
| `--file` | description facultative (défaut : DOSSIER/specs.json s'il existe) |
| `--option` | option d'architecture à exporter (défaut : decision.json, sinon la recommandation) |
| `--force` | écrase un document modifié depuis le dernier export (empreintes gardées dans .spec-pack.json du dossier de la mission, jamais dans le dossier des spécifications) |
| `--check` | contrôle seul un dossier de spécifications déjà écrit, où qu'il ait été copié : chaque lien mène à un fichier du dossier, aucun wikilink, chemin absolu ni URL file: ; code 1 sinon, sans rien exporter |
| `--schema` | affiche le schéma JSON de specs.json sur une ligne, puis s'arrête |

Codes de sortie : 0 documents écrits, ou dossier contrôlé sans erreur (avertissements possibles : option seulement recommandée, pièce non vérifiée, document gardé car modifié, lien hors du dossier retiré) ; 1 exigences.json absent, pièce ou specs.json invalide, option inconnue, relecture en échec, lien sortant ou chemin de la machine ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`requirements-catalog`](requirements-catalog.md) (`req_build.py`, facultatif) : valider exigences.json contre son schéma.
- Utilise [`architecture-options`](architecture-options.md) (`options_build.py`, facultatif) : valider options.json et decision.json contre leur schéma.
- Utilise [`domain-design`](domain-design.md) (`domain_build.py`, facultatif) : valider domaines.json contre son schéma.
- Utilise [`data-model`](data-model.md) (`model_build.py`, facultatif) : valider modele.json contre son schéma et reprendre son schéma Mermaid (entités, champs, clés) dans architecture.md.
- Utilise [`api-contract`](api-contract.md) (`api_build.py`, facultatif) : valider api.json contre son schéma.
- Utilise [`test-plan`](test-plan.md) (`test_build.py`, facultatif) : valider recette.json contre son schéma.
- Utilise [`tender-response`](tender-response.md) (`assumptions.py`, facultatif) : valider registre.json contre son schéma.
- Utilise [`design-system`](design-system.md) (`ds_build.py`, facultatif) : valider design-system.json contre son schéma.
- Utilise [`mockup-to-html`](mockup-to-html.md) (`page_build.py`, facultatif) : valider les pages décrites d'après les maquettes contre leur schéma.
- Utilise [`mockup-to-html`](mockup-to-html.md) (`ux_review.py`, facultatif) : valider revue-ux.json contre son schéma.
- Utilise [`solution-estimate`](solution-estimate.md) (`lib/estimate_ai.py`, facultatif) : valider et reprendre dans livraison.md le coût IA du développement estimé au chiffrage (&lt;nom&gt;.ia.json).
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, facultatif) : lire le nom de la mission et le dossier de son workflow dans mission.json.
- Passe la main à [`requirements-catalog`](requirements-catalog.md) : exigences.json manque ou une exigence est à reformuler : le catalogue se corrige à la source, puis l'export se relance.
- Passe la main à [`test-plan`](test-plan.md) : des exigences sont sans critère d'acceptation (counts.without_criteria) : écrire les cas de recette, puis relancer l'export.
- Passe la main à [`mockup-to-html`](mockup-to-html.md) : la mission a des maquettes mais pas encore de pages décrites ni de revue UX : les produire, puis relancer l'export.
- Passe la main à `utilisateur` : les spécifications sont écrites : donner le dossier (README.md et le document de l'aspect traité) à l'outil de développement IA choisi, quel qu'il soit ; spec_pack.py --check avant de transmettre une copie.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **spec-pack** : Mission extraite en dossier de spécifications autonome : exigences renumérotées FR-n et NFR-n avec leur identifiant d'origine, fonctionnalités de specs.json puis contextes délimités, option décidée en décisions AD-n, cas de recette en critères d'acceptation, un lot par fonctionnalité et une story par FR, traçabilité dans README.md ; pile technique tirée de specs.json, de la cible des maquettes et des composants (version reprise d'options.json) ; ux.md tiré du design system, de la page, du découpage et de la revue UX, maquettes HTML copiées dans maquettes/ avec leur arborescence ; second export inchangé, document repris à la main gardé, export vers un autre dossier avec une autre option, contrôlé par --check. Coût IA du développement estimé au chiffrage (chiffrage.ia.json) repris dans livraison.md. Seule l'architecture validée est jointe : schémas de l'option retenue (page de architectures.drawio comprise), ni options.md ni ADR, alternatives réduites à une ligne d'AD-1 ; modèle de données en Mermaid complet (champs, clés) et image jointe.
- **spec-pack-erreurs** : specs.json refusé avec le chemin et la valeur proche, option inconnue, dossier sans catalogue d'exigences : code 1, aucun fichier ; coût IA du développement mal formé refusé ; sans option ni recette, export réduit et pièces absentes signalées, recommandation non décidée avertie. Version d'un composant sans technologie refusée par options_build.py.
- **spec-pack-autonome** : Bundle autonome, même exporté dans le dossier de la mission : pièces citées copiées dans annexes/ et maquettes/, liens recalés sur les copies (Markdown, HTML, CSS), image visée hors des pages copiée à son tour, lien vers une note du vault, un autre Markdown ou un wikilink réduit à son texte et signalé ; lien sortant écrit dans specs.json refusé (code 1, aucun fichier). Bundle copié seul ailleurs : --check sans erreur, aucune trace de la mission (frontmatter sans marque ni empreinte, noms des pièces et des documents sources absents, état gardé dans .spec-pack.json de la mission) ; chemin absolu détecté par --check.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/spec-pack/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/spec-pack/contract.json)
