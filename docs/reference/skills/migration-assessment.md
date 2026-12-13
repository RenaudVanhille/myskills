<!-- Fichier généré par scripts/build.py depuis skills/migration-assessment/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `migration-assessment`

[Tous les agents et skills](../README.md)

Évalue un portefeuille d'applications pour une migration vers le cloud (ou un autre hébergement) selon les 6R : réhéberger, replateformer, refondre, racheter, retirer ou conserver, avec la raison, l'effort et le risque de chaque choix. Le script contrôle les dépendances, les retraits, l'obsolescence et l'hébergeur cible, puis calcule les vagues de migration. À utiliser pour une étude de migration, un plan de sortie d'un datacenter, une rationalisation du portefeuille applicatif ou un inventaire à trier en 6R.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Description JSON du portefeuille d'applications et de la stratégie 6R de chacune (assess_build.py --schema), tirée d'un inventaire (CSV, POS d'urbanization-map, documents)
- Facultatif : exigences.json (requirements-catalog), cité par les applications ; l'hébergeur cible (shared/providers.json)

## Sorties

- &lt;nom&gt;.md : synthèse par stratégie, tableau des applications, vagues de migration, points d'attention
- &lt;nom&gt;.csv : une ligne par application (stratégie, effort, risque, vague)
- &lt;nom&gt;.waves.json : vagues de migration, reprises par transition-roadmap

## Scripts

### `assess_build.py`

Contrôle l'évaluation 6R (dépendances connues et sans cycle, application retirée encore utilisée, refactor d'effort S, rehost d'une technologie hors support, repurchase sans cible, application critique à risque élevé sans parade, données sensibles chez un hébergeur extraterritorial, références vers les exigences) et calcule les vagues de migration selon les dépendances.

```text
uv run scripts/assess_build.py MIGRATION.json [--out-dir DOSSIER] [--max-per-wave N] [--today AAAA-MM-JJ] | --schema
```

| Option | Effet |
| --- | --- |
| `MIGRATION.json` | description du portefeuille et des stratégies |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json) |
| `--max-per-wave` | nombre maximal d'applications par vague (défaut : sans limite) |
| `--today` | date de référence des fins de support (défaut : aujourd'hui) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 évaluation et vagues écrites (avertissements possibles : cohérences à vérifier) ; 1 description invalide, dépendance inconnue ou en cycle, application retirée encore utilisée, hébergeur ou exigence inconnus ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`cloud-architecture`](cloud-architecture.md) (`lib/providers.json`, obligatoire) : catalogue commun des hébergeurs.
- Passe la main à [`transition-roadmap`](transition-roadmap.md) : planifier les vagues dans la feuille de route de transition (waves dans sa description).
- Passe la main à [`cloud-architecture`](cloud-architecture.md) : décrire et dessiner l'architecture cible des applications migrées.
- Passe la main à [`data-protection`](data-protection.md) : des données sensibles partent chez un hébergeur soumis à des lois extraterritoriales.
- Passe la main à [`solution-estimate`](solution-estimate.md) : chiffrer la migration à partir des efforts et des vagues.
- Passe la main à `utilisateur` : faire valider chaque retrait d'application et les stratégies des applications critiques.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **migration-6r** : Évaluation 6R d'un portefeuille : compteurs par stratégie, vagues selon les dépendances (bornées par --max-per-wave), socle hors support réhébergé, refactor d'effort S et données sensibles chez un hébergeur extraterritorial signalés ; vagues reprises par la feuille de route, chemin critique et échéance dépassée ; workflow migration-cloud.
- **migration-erreurs** : Description refusée avec le chemin et la valeur proche ; dépendance inconnue, cycle, application retirée encore utilisée, hébergeur et exigence inconnus signalés d'un coup ; feuille de route fautive, prédécesseur inconnu et cycle ; aucun fichier produit.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/migration-assessment/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/migration-assessment/contract.json)
