<!-- Fichier généré par scripts/build.py depuis skills/data-protection/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `data-protection`

[Tous les agents et skills](../README.md)

Prépare la conformité RGPD d'une solution : fiches du registre des traitements (article 30) et analyse d'impact relative à la protection des données (AIPD, article 35), avec nécessité de l'AIPD selon les critères du CEPD, transferts hors UE, hébergeur extraterritorial, risques pour les personnes notés en gravité et vraisemblance, mesures liées aux exigences et aux menaces STRIDE. Les contrôles et la carte des risques sont faits par script. À utiliser pour une analyse RGPD, une AIPD (DPIA), un registre des traitements ou un dossier d'homologation.

**Niveau** : complexe (concevoir, analyser, modèle puissant).

## Entrées

- Description JSON des traitements de données personnelles et des risques pour les personnes (dpia_build.py --schema)
- Facultatif : exigences.json (requirements-catalog) et le .threats.md (threat-model), cités par les mesures ; l'hébergeur (shared/providers.json)

## Sorties

- &lt;nom&gt;.registre.md : fiches du registre des traitements (art. 30)
- &lt;nom&gt;.aipd.md : analyse d'impact (critères, risques, carte gravité × vraisemblance, mesures, résiduels, points à valider)

## Scripts

### `dpia_build.py`

Contrôle la description des traitements et des risques (nécessité de l'AIPD selon les critères du CEPD, base légale, données sensibles, durée de conservation, transferts hors EEE sans garantie, hébergeur extraterritorial, événements redoutés couverts, résiduel jamais supérieur à l'initial, résiduel élevé qui appelle la consultation de la CNIL, références vers les exigences et les menaces), calcule les niveaux et la carte des risques, écrit le registre et l'AIPD ; propose ce qui se déduit sans jugement : critères du CEPD tirés des données, et pour chaque risque sources, impacts et mesures (exigences de sécurité, conformité, disponibilité ; menaces STRIDE des flux du traitement et des stockages) quand la description ne les donne pas.

```text
uv run scripts/dpia_build.py AIPD.json [--draft] [--out-dir DOSSIER] [--vault VAULT --folder DOSSIER_DU_VAULT] | --schema
```

| Option | Effet |
| --- | --- |
| `AIPD.json` | description des traitements et des risques |
| `--draft` | écrire seulement &lt;nom&gt;.draft.json : un risque par traitement et événement redouté encore sans risque, avec sources, impacts et mesures proposés, à coter |
| `--out-dir` | dossier du registre et de l'AIPD (défaut : celui du .json) |
| `--vault` | vault Obsidian où écrire une note traitement par traitement et une note risque par risque |
| `--folder` | dossier des notes dans le vault, celui du workflow ; avec --vault |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 registre et AIPD écrits (avertissements possibles : critères, résiduels élevés, événements non couverts) ; avec --draft, propositions écrites ; 1 description invalide, traitement ou référence inconnus, transfert hors EEE sans garantie, conservation manquante, résiduel supérieur à l'initial ; aucun fichier produit.

## Liens avec les autres skills et agents

- Utilise [`markdown-to-obsidian`](markdown-to-obsidian.md) (`lib/vault_ontology.py`, obligatoire) : ontologie du vault Obsidian (source unique) : construire et vérifier les notes écrites.
- Utilise [`mission-workspace`](mission-workspace.md) (`lib/workspace.py`, obligatoire) : espace de travail de la mission (mission.json, vault et dossiers par défaut).
- Utilise [`cloud-architecture`](cloud-architecture.md) (`lib/providers.json`, obligatoire) : catalogue commun des hébergeurs.
- Passe la main à [`threat-model`](threat-model.md) : les menaces STRIDE de l'architecture ne sont pas encore analysées : elles nourrissent les risques et les mesures.
- Passe la main à [`decision-log`](decision-log.md) : noter au journal un risque accepté et sa raison, soumettre l'AIPD à la revue.
- Passe la main à [`document-publisher`](../agents/document-publisher.md) : le registre ou l'AIPD doivent être livrés en Word ou PDF.
- Passe la main à `utilisateur` : faire valider l'analyse par le délégué à la protection des données et décider d'un risque résiduel élevé.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **rgpd-aipd** : Registre et AIPD : AIPD requise (deux critères du CEPD), hébergeur extraterritorial signalé, transfert hors EEE encadré compté (pays de l'EEE ignoré), risque résiduel élevé avec la consultation CNIL, mesures reliées aux exigences et aux menaces ; notes traitement et risque conformes à l'ontologie du vault.
- **rgpd-erreurs** : Description refusée avec le chemin et la valeur proche ; incohérences (hébergeur inconnu, durée manquante, transfert hors EEE sans garantie, traitement inconnu, résiduel supérieur, référence inconnue) toutes signalées, sans fichier produit.
- **rgpd-brouillon** : AIPD cotée seulement : --draft propose les risques manquants (un par traitement et événement redouté) avec sources, impacts et mesures tirées des exigences et des menaces des flux du traitement ; la construction reprend les propositions pour ce que le modèle n'écrit pas et ajoute le critère déduit des données sensibles.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/data-protection/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/data-protection/contract.json)
