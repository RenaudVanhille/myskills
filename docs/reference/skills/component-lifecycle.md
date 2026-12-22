<!-- Fichier généré par scripts/build.py depuis skills/component-lifecycle/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `component-lifecycle`

[Tous les agents et skills](../README.md)

Obsolescence et vulnérabilités des composants d'une solution : inventaire tiré des manifestes (npm, Python, Maven, NuGet, Go, PHP, Dockerfile) ou d'un SBOM CycloneDX, fin de support et vulnérabilités connues lues dans des bases publiques téléchargées avant, sans jamais envoyer la liste des composants dehors, priorités de mise à niveau et SBOM. À utiliser pour l'obsolescence, un SBOM, des CVE ou les versions d'une architecture.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Dépôt, manifestes (package-lock.json, requirements.txt, uv.lock, poetry.lock, pom.xml, csproj, go.mod, composer.lock, Dockerfile) ou SBOM CycloneDX JSON
- Description JSON des composants (composants.json), écrite d'abord par lifecycle_build.py --draft : versions, produits, horizon, décisions
- Bases publiques locales, téléchargées avant par lifecycle_data.py : endoflife.date et OSV

## Sorties

- &lt;nom&gt;.md : composants à mettre à niveau par priorité, calendrier de fin de support, décisions, non vérifiés, dates des bases
- &lt;nom&gt;.csv : tous les composants, relu par le script
- &lt;nom&gt;.cdx.json : SBOM CycloneDX 1.6

## Scripts

### `lifecycle_data.py`

Télécharge avant l'analyse les bases publiques entières : tous les produits d'endoflife.date et tous les avis OSV des écosystèmes demandés, indexés en local ; la liste des composants ne sort jamais ; redirection vers un autre hôte refusée ; une base en échec garde la précédente. --from-dir copie depuis un dossier.

```text
uv run scripts/lifecycle_data.py [--ecosystems PyPI,npm,Maven] [--data DOSSIER] [--from-dir DOSSIER] | --status
```

| Option | Effet |
| --- | --- |
| `--ecosystems` | écosystèmes séparés par des virgules : PyPI, npm, Maven, NuGet, Go, Packagist, crates.io, RubyGems |
| `--data` | dossier des bases (défaut : cache de myskills, ou variable MYSKILLS_LIFECYCLE) |
| `--from-dir` | copier depuis ce dossier (produits.json, &lt;écosystème&gt;.zip ou &lt;écosystème&gt;/) au lieu de télécharger |
| `--status` | dire quelles bases sont présentes, sans rien télécharger |

Codes de sortie : 0 bases à jour, ou état donné ; 1 écosystème inconnu ou téléchargement en échec : la base précédente est gardée.

### `lifecycle_build.py`

Avec --draft, inventorie les composants des manifestes ou d'un SBOM ; sinon, sans réseau, compare chaque version aux bases locales (fin de support, vulnérabilités), classe en P1, P2, P3, compte ce qui n'a pas pu être vérifié, reprend les décisions et écrit le plan, le CSV et le SBOM.

```text
uv run scripts/lifecycle_build.py composants.json --draft --from CHEMIN [CHEMIN ...] [--title TITRE] [--data DOSSIER] | composants.json [--today AAAA-MM-JJ] [--data DOSSIER] [--out-dir DOSSIER] [--strict] | --schema
```

| Option | Effet |
| --- | --- |
| `composants.json` | composants de la solution |
| `--draft` | écrit l'inventaire, jamais par-dessus un fichier existant |
| `--from` | avec --draft : dépôts, manifestes ou SBOM CycloneDX |
| `--title` | avec --draft : nom de la solution |
| `--data` | dossier des bases (défaut : cache de myskills) |
| `--today` | date du jour (défaut : aujourd'hui) |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--strict` | code 1 si un composant P1 n'a pas de décision (les fichiers sont écrits quand même) |
| `--schema` | affiche le schéma JSON des composants sur une ligne, puis s'arrête |

Codes de sortie : 0 inventaire ou analyse écrits ; manifeste illisible, base ancienne ou absente en avertissement ; 1 description invalide, base de fin de support absente, produit ou composant inconnu : aucun fichier produit ; ou P1 sans décision avec --strict.

## Liens avec les autres skills et agents

- Passe la main à [`migration-assessment`](migration-assessment.md) : les composants P1 changent la stratégie de modernisation d'une application.
- Passe la main à [`regulatory-compliance`](regulatory-compliance.md) : le SBOM ou le suivi des vulnérabilités sert de preuve (Cyber Resilience Act, NIS2, DORA).
- Passe la main à [`solution-estimate`](solution-estimate.md) : les mises à niveau retenues se chiffrent.
- Passe la main à `utilisateur` : télécharger les bases si l'accès est refusé ; décider d'accepter un risque.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **component-lifecycle** : Obsolescence : bases copiées sans réseau (avis retiré ignoré), inventaire d'un dépôt (Python, npm, Maven, Dockerfile), DOCTYPE refusé, fin de support et vulnérabilités classées, préversion comparée, non vérifiés comptés, --strict ; base absente, références inconnues et description invalide refusées sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/component-lifecycle/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/component-lifecycle/contract.json)
