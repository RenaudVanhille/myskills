"""Refus d'exporter un livrable bâti sur des hypothèses que l'utilisateur n'a pas encore validées.

Un workflow mené en mode hypothèses (journal.py mode DOSSIER hypotheses, skill decision-log) garde ses
validations provisoires et ses hypothèses à valider jusqu'à la revue des hypothèses (journal.py confirm). Tant
qu'elle n'est pas faite, ses livrables sont des brouillons : rien ne part au client. Lu seulement : workflow.json
du dossier du Markdown ou d'un dossier parent, jusqu'à la racine de la mission (mission.json).
"""

import json
from pathlib import Path


def unconfirmed(doc: Path) -> str | None:
    """Message d'erreur si `doc` appartient à un workflow dont la revue des hypothèses reste à faire, sinon None."""
    for folder in [doc.resolve().parent, *doc.resolve().parent.parents]:
        state_file = folder / "workflow.json"
        if state_file.is_file():
            try:
                state = json.loads(state_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            answered = {r for e in state.get("entries", []) if e.get("kind") == "reponse" for r in e.get("refs", [])}
            assumed = sum(1 for e in state.get("entries", []) if e.get("confirm") and e.get("id") not in answered)
            provisional = sum(1 for s in state.get("stages", []) if s.get("provisional"))
            if not assumed and not provisional:
                return None
            return (f"brouillon du mode hypothèses ({state_file}) : {assumed} hypothèse(s) à valider, {provisional} "
                    "étape(s) validée(s) provisoirement ; faites d'abord la revue des hypothèses avec l'utilisateur "
                    "(journal.py confirm), ou exportez un brouillon interne avec --draft")
        if (folder / "mission.json").is_file():
            return None
    return None
