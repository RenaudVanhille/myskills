<!-- Fichier généré par scripts/build.py depuis skills/well-architected-review/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `well-architected-review`

[Tous les agents et skills](../README.md)

Contrôle une architecture cloud décrite en JSON contre l'AWS Well-Architected Framework, l'Azure Well-Architected Framework et le Google Cloud Well-Architected Framework (fiabilité, sécurité, opérations, performances, coûts, durabilité) et contre les conventions de schéma des fournisseurs. À utiliser dès la définition d'une architecture (piliers) puis sur le schéma (conventions).

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Description JSON de l'architecture, celle de cloud_build.py (skill cloud-architecture) ; à la définition, la description cloud d'une option (schemas/option-&lt;id&gt;.cloud.json d'architecture-options)
- Facultatif : accept, les écarts acceptés avec leur raison

## Sorties

- &lt;sujet&gt;.wa.md : synthèse par pilier, constats (règle, pilier, gravité, élément, correction, référence du cadre), points hors du schéma

## Scripts

### `wa_check.py`

Contrôle la même description contre l'AWS Well-Architected Framework, l'Azure Well-Architected Framework et le Google Cloud Well-Architected Framework (fiabilité, sécurité, excellence opérationnelle, performances, coûts, durabilité) et contre les conventions de schéma des fournisseurs (imbrication région, VPC/VNet, zone, sous-réseau ; icônes officielles) : un constat par règle enfreinte, avec pilier, gravité, élément, correction et référence du cadre ; écrit &lt;sujet&gt;.wa.md.

```text
uv run scripts/wa_check.py SUJET.json [--out SUJET.wa.md] [--scope tout|piliers|conventions] [--fail-on haute|moyenne|basse|aucune] [--vault VAULT --folder DOSSIER_DU_VAULT [--option ID]] | --rules | --schema
```

| Option | Effet |
| --- | --- |
| `SUJET.json` | description de l'architecture (celle de cloud_build.py) |
| `--out` | fichier Markdown (défaut : &lt;sujet&gt;.wa.md) |
| `--scope` | règles appliquées : piliers à la définition de l'architecture (description d'une option, avant tout schéma), conventions au dessin, tout (défaut) pour un schéma terminé |
| `--fail-on` | code de sortie 1 dès un constat non accepté de cette gravité ou plus (défaut : haute ; aucune : jamais) |
| `--rules` | liste les règles (identifiant, pilier, gravité), puis s'arrête |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--vault` | vault Obsidian où écrire aussi la revue, selon son ontologie : une note revue-well-architected et une note par constat, reliées à la note de l'option |
| `--folder` | dossier des notes dans le vault, celui du workflow (Workflows/&lt;titre&gt;) ; avec --vault |
| `--option` | identifiant de l'option évaluée : relation evalue vers sa note Options/Option &lt;id&gt; du vault |

Codes de sortie : 0 revue écrite, aucun constat non accepté au seuil --fail-on ; 1 description illisible, erreur, ou constat non accepté au seuil --fail-on ; le rapport et &lt;sujet&gt;.wa.md sont tout de même produits sauf erreur.

## Liens avec les autres skills et agents

- Utilise [`cloud-architecture`](cloud-architecture.md) (`cloud_build.py`, obligatoire) : lire la description comme le schéma : types de services, groupes, frontières et numéros de flux F1, F2....
- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Utilise [`cloud-architecture`](cloud-architecture.md) (`lib/providers.json`, obligatoire) : catalogue commun des hébergeurs.
- Passe la main à [`cloud-architecture`](cloud-architecture.md) : corriger la description puis reconstruire le schéma.
- Passe la main à [`threat-model`](threat-model.md) : préparer aussi le modèle de menaces STRIDE.
- Passe la main à `utilisateur` : un écart est voulu : sa raison va dans accept.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **cloud-well-architected** : wa_check.py : architecture conforme sans constat, écarts aux piliers et aux conventions de schéma, constat accepté.
- **vault-revues** : Revue Well-Architected, modèle de menaces et chiffrage versés au vault du workflow : notes revue-well-architected, constat, modele-menaces, chiffrage et lot reliées à l'option et aux exigences, conformes à l'ontologie (vault_check --strict) ; sous-dossiers courts (Option A, titre coupé), l'ancien dossier au titre long vidé de ses notes générées.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/well-architected-review/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/well-architected-review/contract.json)
