# Plusieurs scénarios de solution

À lire quand l'utilisateur demande de chiffrer plusieurs scénarios.

Un scénario est une option d'`options.json`, chiffrée dans son propre
`scenario-<id>.json` (à ne pas confondre avec les hypothèses de production,
champ `scenarios`, calculées pour chacun) :

```bash
uv run scripts/estimate_build.py scenario-a.json --draft --option A
uv run scripts/estimate_build.py scenario-b.json --draft --option B --like scenario-a.json
uv run scripts/solutions_compare.py DOSSIER
```

`--like` (premier scénario déjà estimé) reprend taux, horizon, budget, marges
et lots des composants identiques : n'estimez que ce qui diffère.
`solutions_compare.py` chiffre chaque scénario et écrit `scenarios.md` ; un
même travail chiffré différemment s'aligne ou se justifie dans `note`.
Une fois l'option retenue chiffrée en détail, `--final chiffrage.json` écrit
`variantes.md` avec ses chiffres.
