<!-- Fichier généré par scripts/build.py depuis skills/risk-register/contract.json et SKILL.md : ne pas le modifier à la main. -->

# Skill `risk-register`

[Tous les agents et skills](../README.md)

Registre des risques d'un projet ou d'une offre : probabilité, impact en jours ou en euros, réponse, propriétaire et risque résiduel. Le script contrôle le registre, calcule l'exposition, la matrice probabilité-impact et la provision pour risques (espérance et P80 par simulation) en pourcentage du coût de réalisation. À utiliser pour un registre ou une matrice des risques, ou pour justifier la provision pour risques d'un chiffrage.

**Niveau** : moyen (rédiger ou corriger, modèle standard).

## Entrées

- Description JSON du registre (risques.json, risk_build.py --schema) : titre, devise, taux journalier moyen, coût de réalisation facultatif, et par risque : catégorie, cause, conséquence, probabilité (en % ou par niveau), impact en jours ou en euros, réponse, mesure, coût de la mesure, propriétaire, risque résiduel, références
- Facultatif : exigences.json (requirements-catalog) pour vérifier les références, &lt;nom&gt;.totaux.json (solution-estimate) pour le coût de réalisation

## Sorties

- &lt;nom&gt;.md : synthèse de la provision, matrice probabilité-impact 5 × 5 du risque résiduel, registre trié par exposition
- &lt;nom&gt;.csv : registre, séparateur point-virgule, relu par le script
- &lt;nom&gt;.provision.json : espérance, P50, P80, P90, coût des mesures et pourcentage du coût de réalisation, à reporter dans contingency de solution-estimate

## Scripts

### `risk_build.py`

Construit le registre des risques : identifiants uniques, mesure et propriétaire pour toute réponse autre qu'accepter, risque résiduel jamais plus grave que l'initial, références vérifiées dans exigences.json (clauses et hypothèses de l'offre admises) ; impact en euros (jours × taux), exposition initiale et résiduelle, matrice 5 × 5 probabilité-impact, provision pour risques des risques ouverts (espérance, P50, P80, P90 par simulation à graine fixe, coût des mesures), en pourcentage du coût de réalisation hors provision déjà comptée (--totals ou build_cost) pour contingency de solution-estimate ; écrit &lt;nom&gt;.md, &lt;nom&gt;.csv relu et &lt;nom&gt;.provision.json. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).

```text
uv run scripts/risk_build.py risques.json [--out-dir DOSSIER] [--requirements exigences.json] [--totals FICHIER.totaux.json] [--scenario ID] | --schema
```

| Option | Effet |
| --- | --- |
| `risques.json` | registre des risques décrit par le modèle |
| `--out-dir` | dossier des fichiers produits (défaut : celui du .json ; depuis donnees/, le .md va à la racine du workflow) |
| `--requirements` | exigences.json : chaque exigence citée par un risque doit y exister (R-01, H-01, D-001, M001 : autres registres, non vérifiés) |
| `--totals` | &lt;nom&gt;.totaux.json de solution-estimate : coût de réalisation, sa provision (contingency) retirée, pour le pourcentage |
| `--scenario` | hypothèse des totaux (sans-ia, avec-ia, ia-natif ; défaut : scenario de la description, sinon la première) |
| `--schema` | affiche le schéma JSON de la description sur une ligne, puis s'arrête |

Codes de sortie : 0 registre écrit (provision en euros seulement, sans coût de réalisation, en avertissement) ; 1 description invalide, identifiant en double, réponse sans mesure ou sans propriétaire, résiduel plus grave que l'initial, référence inconnue, impact en jours sans taux ; aucun fichier produit.

## Liens avec les autres skills et agents

- Passe la main à [`solution-estimate`](solution-estimate.md) : la provision est calculée : reporter percent de &lt;nom&gt;.provision.json dans contingency du chiffrage.
- Passe la main à [`tender-response`](tender-response.md) : un risque se traite par une question au client, une réserve ou une hypothèse de l'offre : l'ajouter au registre des hypothèses.

## Exemples tirés des tests

Chaque cas de `tests/cases.json` est joué par `uv run tests/run.py` : ce qui suit marche.

- **risk-register** : Registre des risques : impact en jours converti au taux, exposition et résiduel, matrice, provision P80 par simulation à graine fixe en % du coût de réalisation de l'hypothèse choisie, sans la provision déjà comptée dans les totaux, risque clos hors provision ; description invalide (identifiant, catégorie, probabilité, clé d'impact) refusée d'un coup ; registre incohérent (mesure et propriétaire absents, doublon, résiduel pire, référence inconnue, jours sans taux) refusé sans fichier.

## Fichiers

- Consigne de l'agent : [`SKILL.md`](../../../skills/risk-register/SKILL.md)
- Contrat, qui fait foi : [`contract.json`](../../../skills/risk-register/contract.json)
