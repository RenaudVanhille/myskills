# Le vault Obsidian

Pour qui relit une mission dans Obsidian. Le vault est la mémoire partagée de
la mission : les scripts y écrivent une note par exigence, document, terme,
option, étape et décision, et vous pouvez y relire, annoter et valider.

## Ouvrir le vault

Ouvrez le dossier de la mission comme vault dans Obsidian. Les notes générées
sont dans `vault/` ; les fichiers de la mission (livrables, documents) sont
liés depuis les notes, sans copie : une seule version de chaque fichier.

Chaque workflow a son dossier (par défaut `Workflows/<titre>`) :

| Note ou dossier | Contenu |
| --- | --- |
| Note d'index du workflow | s'ouvre sur « À faire maintenant », puis l'avancement |
| `Exigences/` | une note par exigence, liée à la section citée de son document source |
| `Documents/` | une note par document des sources |
| `Glossaire/` | une note par terme |
| `Options/` | une note par option d'architecture, avec ses évaluations |
| `Étapes/` | une note par étape : livrables et décisions (`D-001`...) |
| `Revues/` | une note de revue par étape soumise |
| `Tableaux.base` | vues tableau (exigences par priorité, risques ouverts par gravité...) |
| `Carte.canvas` | carte des liens : workflow, exigences, options, revues, risques |

`Tableaux.base` et `Carte.canvas` utilisent les plugins cœur d'Obsidian
(Bases et Canvas) : rien à installer.

## Valider dans Obsidian

Une étape soumise a sa note `Revues/Revue <étape>`. Mettez sa propriété
`revue` à `validée` ou `retour`, et écrivez votre retour sous
« Votre retour ». L'agent lit la note et trace la décision comme prise dans
Obsidian. Après un retour, la note s'ouvre sur « Ce qui a changé depuis la
version relue » : vous ne relisez que l'écart.

## Écrire vos notes

Chaque note générée finit par une section « Mes notes » : c'est votre place,
gardée à chaque réécriture. Deux callouts y sont relus par l'agent :

```markdown
> [!question] Le SLA de 99,9 % vaut-il aussi la nuit ?

> [!retour] Option B : le coût de licence est sous-estimé.
```

À la commande suivante, chacun devient une question ou une annotation du
journal. Une note générée devenue inutile mais annotée n'est pas supprimée.
Les notes que vous créez vous-même ne sont jamais touchées.

## Ce qu'il ne faut pas faire

- Modifier le texte d'une note générée hors de « Mes notes » : il sera
  réécrit au prochain passage.
- Réarranger `Carte.canvas` en place : copiez-la d'abord. Une carte où vous
  avez ajouté un nœud n'est plus touchée.
