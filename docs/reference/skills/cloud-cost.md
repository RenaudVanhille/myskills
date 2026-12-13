<!-- Fichier généré par scripts/build.py depuis skills/cloud-cost/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `cloud-cost`

[Tous les agents et skills](../README.md)

Estime et compare le coût de fonctionnement mensuel d'options d'architecture cloud (AWS, Azure, Google Cloud, OVHcloud, Scaleway, ou prix propres) : consommations par option (calcul, conteneurs, base de données, stockage, réseau, journaux), plages horaires, remise d'engagement, production et hors production, calculées par script sur une grille de prix locale. Signale les prix à vérifier, le hors production allumé en continu et les postes oubliés. À utiliser pour un coût de run, une estimation FinOps, comparer des options sur leur coût d'hébergement ou préparer les lignes d'infrastructure d'un chiffrage.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Les options d'architecture cloud à comparer (options.json d'architecture-options, ou leurs schémas cloud) et le dimensionnement connu : volumes, utilisateurs, données
- Description JSON des consommations par option (cost_build.py --schema) : service de la grille, quantité, environnement, plage horaire, prix propre et sa base, remise d'engagement
- Facultatif : une grille de prix propre (devis, grille vérifiée), de même forme que references/prix.json

## Sorties

- &lt;nom&gt;.md : comparaison des options (par mois, par an, sur l'horizon, production et hors production), coût par catégorie, détail des lignes avec la base de chaque prix
- &lt;nom&gt;.csv : une ligne par consommation (séparateur ;)
- Avec --infra : &lt;nom&gt;.infra.json, les lignes d'infrastructure du chiffrage de l'option (solution-estimate)

## Scripts

### `cost_build.py`

Vérifie hébergeurs et services de la grille, calcule chaque consommation (prix horaire et plage, ou prix mensuel), la remise d'engagement, le coût mensuel par catégorie et par environnement, annuel et sur l'horizon, classe les options ; signale les prix indicatifs à vérifier, le hors production allumé en continu avec l'économie d'un arrêt, les postes souvent oubliés (trafic sortant, sauvegardes, journaux) et le budget dépassé ; écrit la comparaison et le CSV, relit le CSV pour vérifier les totaux ; avec --infra, écrit les lignes d'infrastructure du chiffrage.

```text
uv run scripts/cost_build.py couts.json [--out-dir DOSSIER] [--infra OPTION] | --schema
```

| Option | Effet |
| --- | --- |
| `couts.json` | description des consommations par option |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--infra` | option dont écrire les lignes d'infrastructure du chiffrage (&lt;nom&gt;.infra.json) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 comparaison écrite et CSV vérifié (avertissements possibles : prix indicatifs, postes oubliés, budget) ; 1 description invalide, hébergeur ou service inconnu, prix absent sans unit_cost, base manquante, grille illisible ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`solution-estimate`](solution-estimate.md) (`estimate_build.py`, facultatif) : vérifier les lignes d'infrastructure de --infra contre le schéma du chiffrage.
- Utilise [`cloud-architecture`](cloud-architecture.md) (`lib/providers.json`, obligatoire) : catalogue commun des hébergeurs.
- Passe la main à [`architecture-options`](architecture-options.md) : le coût de fonctionnement change la note du critère cout d'une option.
- Passe la main à [`solution-estimate`](solution-estimate.md) : chiffrer l'option retenue : ses lignes d'infrastructure viennent de --infra.
- Passe la main à `utilisateur` : valider le dimensionnement et faire vérifier les prix indicatifs avant tout engagement.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **couts-cloud** : Coût de run de deux options : prix de la grille et prix propre, remise d'engagement, plages horaires, hors production allumé en continu, postes oubliés, classement, CSV relu, lignes d'infrastructure du chiffrage vérifiées ; hébergeur, service, prix et bases manquants refusés.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/cloud-cost/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/cloud-cost/contract.json)
