<!-- Fichier généré par scripts/build.py depuis skills/cloud-architecture/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `cloud-architecture`

[Tous les agents et skills](../README.md)

Dessine des schémas d'architecture cloud en draw.io avec les icônes officielles AWS, Azure, GCP et Kubernetes : déploiement (régions, VPC, sous-réseaux), réseau et flux (matrice des flux), cluster Kubernetes, haute disponibilité et PRA (RPO, RTO), pipeline data ou CI/CD GitOps. Sa description sert aussi au modèle de menaces STRIDE (threat-model) et à la revue Well-Architected (well-architected-review). À utiliser pour un architecte solution, à partir d'une description ou de code d'infrastructure.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Décision de diagram-brief : public et destination
- Description JSON de l'architecture : title, provider (aws, azure, gcp, k8s ou hébergeur souverain : ovh, outscale, cloud-temple, scaleway, s3ns, bleu, numspot, sur-site), qualifications, view, items (groupes imbriqués et services typés), flows, objectives ; ou du code d'infrastructure (Terraform, CloudFormation, Bicep, docker-compose, manifestes Kubernetes) que iac_import.py traduit en description

## Sorties

- &lt;sujet&gt;.drawio en XML clair, avec les icônes officielles AWS, Azure, GCP ou Kubernetes (formes génériques de la charte pour les hébergeurs souverains), à côté de sa description &lt;sujet&gt;.json
- Vue network (ou --matrix) : &lt;sujet&gt;.flows.md, la matrice des flux
- Après export : &lt;sujet&gt;.drawio.png (une image par page), .svg ou .pdf

## Scripts

### `cloud_build.py`

Construit le schéma draw.io (mise en page des groupes imbriqués en colonnes dans le sens des flux, repliée sur plusieurs rangées plutôt que sur une seule ligne, flèches qui contournent les services, icônes officielles livrées dans draw.io, flux, titre, RPO/RTO, légende), puis le vérifie avec check_drawio.py du skill drawio-diagram s'il est installé.

```text
uv run scripts/cloud_build.py SUJET.json [--out SUJET.drawio] [--view deployment|network|kubernetes|dr|pipeline|threats] [--matrix] [--export png|svg] | --types [aws|azure|gcp|k8s|generic] | --schema
```

| Option | Effet |
| --- | --- |
| `SUJET.json` | description de l'architecture |
| `--out` | fichier .drawio (défaut : même nom) |
| `--view` | vue, prioritaire sur celle de la description |
| `--matrix` | écrit aussi &lt;sujet&gt;.flows.md (toujours en vue network) |
| `--types` | liste les types de services et de groupes connus, puis s'arrête |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |
| `--export` | exporte aussi l'image (diagram-export) dans le même appel : rapport export, une erreur si l'export échoue |

Codes de sortie : 0 schéma produit sans erreur ; 1 description illisible ou erreur.

### `iac_import.py`

Écrit la description de cloud_build.py depuis le code d'infrastructure : ressources Terraform (AWS, Azure, Google), CloudFormation (AWS, YAML ou JSON) et Bicep (Azure), services docker-compose et manifestes Kubernetes deviennent services typés, réseaux et namespaces des groupes, références et dépendances des flux ; la description est validée contre le schéma d'entrée de cloud_build.py et construite à blanc avant d'être écrite.

```text
uv run scripts/iac_import.py SOURCE [...] [--out SUJET.json] [--title T]
```

| Option | Effet |
| --- | --- |
| `SOURCE` | fichier .tf, docker-compose (.yml) ou manifeste Kubernetes (.yaml), ou dossier qui en contient |
| `--out` | description écrite (défaut : &lt;première source&gt;.cloud.json) |
| `--title` | titre du schéma (défaut : nom de la première source) |

Codes de sortie : 0 description écrite, conforme et construite sans erreur ; 1 source introuvable ou format non reconnu, aucune ressource reconnue, ressource en double, ou description produite rejetée par cloud_build.py ; rien n'est écrit.

## Liens avec les autres skills et agents

- Utilise [`drawio-diagram`](drawio-diagram.md) (`check_drawio.py`, facultatif) : vérifier le .drawio produit.
- Utilise [`diagram-export`](diagram-export.md) (`export.py`, facultatif) : --export : rendre l'image dans le même appel que la construction.
- Passe la main à [`diagram-export`](diagram-export.md) : exporter et relire l'image.
- Passe la main à [`drawio-diagram`](drawio-diagram.md) : retoucher le .drawio à la main.
- Passe la main à [`mermaid-diagram`](mermaid-diagram.md) : diagramme de séquence des appels entre services pour un parcours.
- Passe la main à [`threat-model`](threat-model.md) : modèle de menaces STRIDE de l'architecture décrite (même description JSON).
- Passe la main à [`well-architected-review`](well-architected-review.md) : revue Well-Architected des piliers ou des conventions de schéma (même description JSON).

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **cloud-colonnes** : Description d'option sans groupe (options_build.py) : services en colonnes dans le sens des flux, flèches de droite à gauche, pas tous sur une ligne.
- **cloud-souverain** : Hébergeurs souverains du catalogue commun (shared/providers.json) : schéma OVHcloud aux formes de la charte, vocabulaire listé par --types, revue Well-Architected par les rôles des services, qualification SecNumCloud exigée (SEC-08) chez un hébergeur qui ne l'a pas, type inconnu avec le type proche.
- **cloud-iac** : Terraform, docker-compose et Kubernetes vers la description de cloud_build.py ; un gabarit Helm et un fichier sans ressource. ; groupes et services dans l'ordre des fichiers, quel que soit le hachage de Python.
- **cloud-iac-cfn-bicep** : CloudFormation (YAML avec balises !Ref, !GetAtt) et Bicep vers la description de cloud_build.py : services, flux tirés des références, ressource sans équivalent signalée.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/cloud-architecture/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/cloud-architecture/contract.json)
