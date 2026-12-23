---
name: component-lifecycle
description: "Obsolescence et vulnérabilités des composants d'une solution : inventaire tiré des manifestes (npm, Python, Maven, NuGet, Go, PHP, Dockerfile) ou d'un SBOM CycloneDX, fin de support et vulnérabilités connues lues dans des bases publiques téléchargées avant, sans jamais envoyer la liste des composants dehors, priorités de mise à niveau et SBOM. À utiliser pour l'obsolescence, un SBOM, des CVE ou les versions d'une architecture."
---

# component-lifecycle

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Le script
inventorie, compare et classe ; vous complétez l'inventaire et proposez les
décisions. Ne relisez pas les fichiers produits : lisez le rapport.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Dépôt, manifestes (package-lock.json, requirements.txt, uv.lock, poetry.lock, pom.xml, csproj, go.mod, composer.lock, Dockerfile) ou SBOM CycloneDX JSON ; Description JSON des composants (composants.json), écrite d'abord par lifecycle_build.py --draft : versions, produits, horizon, décisions ; Bases publiques locales, téléchargées avant par lifecycle_data.py : endoflife.date et OSV.
- **Sorties** : <nom>.md : composants à mettre à niveau par priorité, calendrier de fin de support, décisions, non vérifiés, dates des bases ; <nom>.csv : tous les composants, relu par le script ; <nom>.cdx.json : SBOM CycloneDX 1.6.
- **`lifecycle_data.py`** : Télécharge avant l'analyse les bases publiques entières : tous les produits d'endoflife.date et tous les avis OSV des écosystèmes demandés, indexés en local ; la liste des composants ne sort jamais ; redirection vers un autre hôte refusée ; une base en échec garde la précédente. --from-dir copie depuis un dossier. Rapport JSON (0 succès, 1 erreur).
- **`lifecycle_build.py`** : Avec --draft, inventorie les composants des manifestes ou d'un SBOM ; sinon, sans réseau, compare chaque version aux bases locales (fin de support, vulnérabilités), classe en P1, P2, P3, compte ce qui n'a pas pu être vérifié, reprend les décisions et écrit le plan, le CSV et le SBOM. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `migration-assessment` : les composants P1 changent la stratégie de modernisation d'une application.
- **Passe la main** au skill `regulatory-compliance` : le SBOM ou le suivi des vulnérabilités sert de preuve (Cyber Resilience Act, NIS2, DORA).
- **Passe la main** au skill `solution-estimate` : les mises à niveau retenues se chiffrent.
- **Passe la main** à l'utilisateur : télécharger les bases si l'accès est refusé ; décider d'accepter un risque.

## 1. Préparer les bases

```bash
uv run scripts/lifecycle_data.py --status
uv run scripts/lifecycle_data.py --ecosystems PyPI,npm
```

Le téléchargement prend des bases publiques entières (fin de support,
vulnérabilités de chaque écosystème cité) : rien de la solution ne sort. npm
pèse plus de 200 Mo. Sautez-le si `--status` montre des bases récentes. S'il
est refusé, donnez la commande à l'utilisateur (`--from-dir` copie des fichiers
apportés autrement) ; dans une session sans accès au réseau, dites que les
bases sont à fournir par l'administrateur et poursuivez l'inventaire.

## 2. Inventorier

```bash
uv run scripts/lifecycle_build.py composants.json --draft --from DEPOT --title "Portail"
```

`--from` prend un dépôt, un manifeste ou un SBOM. Sans code (architecture
seulement décrite), écrivez `composants.json` (`--schema`). Dans les deux cas,
ajoutez ce que les manifestes ne disent pas : base de données, système,
serveur d'application, avec `version` et `product` (nom endoflife.date :
`postgresql`, `ubuntu`, `spring-boot`). Une version absente des sources se
demande. `horizon` : date jusqu'à laquelle la solution doit rester soutenue.

## 3. Analyser

```bash
uv run scripts/lifecycle_build.py composants.json
```

`urgent` liste les P1 : vulnérabilité critique ou haute, ou support terminé,
en production. « À vérifier » : la version tombe dans une plage que la base ne
détaille pas. `no_support` et `no_vulns` comptent ce qui n'a pas été vérifié :
dites-le toujours, ce n'est pas une absence de problème.

Une vulnérabilité connue n'est pas toujours exploitable dans la solution :
proposez une décision par P1 dans `decisions` (`component`, `action`, `why`,
`until`, `owner`), l'utilisateur tranche. `accepter` demande une date de fin.
Relancez : le plan reprend les décisions. `--strict` refuse un P1 sans
décision.
