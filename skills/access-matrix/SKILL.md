---
name: access-matrix
description: "Matrice des droits d'une solution : rôles, ressources, actions permises et leur périmètre (ses données, son équipe, tout), données sensibles, séparation des tâches et cumuls interdits, reliés aux exigences et aux opérations des API. Le script signale droit trop large, ressource sans responsable et opération sans rôle, et écrit les tests d'accès permis et refusés. À utiliser pour des habilitations, un RBAC ou « qui peut faire quoi », pas pour les menaces (threat-model)."
---

# access-matrix

Les chemins `scripts/...` sont relatifs au dossier de ce skill. Vous décidez
des rôles et des droits ; le script contrôle et écrit. Ne relisez pas les
fichiers produits : lisez le rapport.

## Contrat

Résumé de [`contract.json`](contract.json), qui fait foi (champs des rapports en JSON Schema).

- **Niveau** : moyen (modèle standard).
- **Entrées** : Description JSON de la matrice (droits.json), écrite d'abord par access_build.py --draft : rôles, ressources, droits et périmètre, séparation des tâches, opérations ; Facultatif : api.json (api-contract) et modele.json (data-model) pour le brouillon, exigences.json (requirements-catalog) pour vérifier les références.
- **Sorties** : <nom>.md : matrice rôles et ressources, droits à justifier, séparation des tâches, rôles par opération d'API, responsables ; <nom>.csv : un droit par ligne, séparateur point-virgule, relu par le script ; <nom>.recette.json : cas de test d'accès permis, refusés et hors périmètre, au format des cas de test-plan.
- **`access_build.py`** : Avec --draft, tire ressources, données personnelles et opérations d'api.json et modele.json ; sinon contrôle rôles, ressources, exigences et opérations cités, refuse un accès large à une donnée sensible sans raison, un cumul d'actions à séparer, une ressource ou une opération sans rôle ; écrit la matrice, le CSV et les cas de test d'accès. Rapport JSON (0 succès, 1 erreur ; description validée, `--schema` affiche son JSON Schema).
- **Lancement** : `uv run "<dossier du skill>/scripts/<script>" ...`, chemin complet écrit dans chaque commande, avec des `/` (une variable ou une fonction shell d'un appel précédent y est vide) ; rapport JSON lu tel quel, sans tube ; fichiers de travail dans `.myskills-tmp/` du dossier de travail, jamais dans le dossier temporaire du système ; sans commande de suppression (shell limité), `mission.py tidy DOSSIER --remove CHEMIN --apply` (skill `mission-workspace`) retire un fichier d'une mission en le rangeant dans `.historique/`.
- **Passe la main** au skill `test-plan` : les cas d'accès rejoignent le plan de recette.
- **Passe la main** au skill `api-contract` : une opération n'a pas de rôle ou doit cesser d'être publique.
- **Passe la main** au skill `threat-model` : un accès large à une donnée sensible reste nécessaire : l'étudier comme menace.
- **Passe la main** à l'utilisateur : un droit ou un cumul n'est pas tranché par les documents.

## 1. Partir de l'existant

```bash
uv run scripts/access_build.py droits.json --draft --api api.json --model modele.json --title "Portail"
```

L'un des deux fichiers suffit. Le brouillon liste les ressources, repère les
données personnelles et rattache chaque opération d'API à une ressource
(`a-preciser` s'il ne sait pas). Sans API ni modèle, écrivez la description.

## 2. Décider des droits

`uv run scripts/access_build.py --schema` affiche le schéma.

- `roles` : un rôle par façon de travailler, pas par personne ni par service.
  `kind` : `interne`, `externe`, `technique` (compte d'une application) ou
  `public` (sans connexion) ;
- `resources` : `sensitive` (`personnelle`, `sante`, `financiere`,
  `confidentielle`) et `owner`, le rôle qui accorde et retire les accès ;
- `grants` : `actions` et `scope`, le plus étroit qui permet le travail
  (`propres`, `equipe`, `entite`, `tout`). Un accès large à une donnée
  sensible demande `why`. `condition` : double authentification, accès tracé,
  durée. `refs` : exigences, dont sortent les tests ;
- `separations` : deux actions qu'un même rôle ne cumule pas sur une
  ressource (créer et valider un paiement) ; `exclusive_roles` : rôles jamais
  donnés à la même personne ;
- `operations` : la ressource et l'action de chaque opération.

Tout ce qui n'est pas accordé est refusé. Un droit que les documents ne
tranchent pas ne se devine pas : gardez le plus étroit et dites-le.

## 3. Construire

```bash
uv run scripts/access_build.py droits.json --requirements exigences.json
```

Le script écrit `droits.md` (matrice, rôles, séparation des tâches,
opérations), `droits.csv` et `droits.recette.json` : ses cas se joignent au
plan de recette (`test-plan`), renumérotés à la suite des siens.
