# Sécurité

## Signaler une faille

En privé, par [un avis de sécurité GitHub](https://github.com/RenaudVanhille/myskills/security/advisories/new),
jamais dans une issue ou une PR publique. Décrivez l'élément touché (skill,
script, agent, pipeline, missions à distance), comment reproduire et l'impact.

## Ce qui compte comme une faille

- Un document, même en partie, envoyé ailleurs qu'aux modèles du harness, ou
  un téléchargement non épinglé pendant un run (règles de `AGENTS.md`, §5).
- Un script qui exécute du code venu d'un document ou d'une description.
- Une PR qui obtient un secret, un accès en écriture ou un runner privé.
- Un contournement de la porte, de l'isolement ou de la publication des
  missions à distance (`deploy/remote-mission/`).

## Contributions et CI

La CI tourne sur les runners du mainteneur, sans secret. Une PR venue d'un
fork n'y lance rien d'elle-même : son code ne s'exécute qu'après relecture,
quand le mainteneur lance les tests à la main. Les mesures avec
un modèle (`tests/cost.py`, `tests/judge.py`) sont lancées par le mainteneur
après relecture, jamais par une PR.
