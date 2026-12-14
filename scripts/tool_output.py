# /// script
# requires-python = ">=3.10"
# ///
"""Sortie des scripts d'outillage du dépôt (check_pr.py, check_commit.py, new_skill.py, pin_model.py).

Lus par une personne (terminal, journal de CI) : bilan en texte par défaut. --json donne le rapport complet sur une
ligne, pour un agent ou un test. Pas de JSON Schema : ce ne sont pas des scripts au service des skills (AGENTS.md §2).
"""

import json
import sys


def emit(report: dict, as_json: bool, title: str, details: list[str] | None = None) -> None:
    """Rapport en JSON sur une ligne, ou titre, détails, erreurs et avertissements en texte."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if as_json:
        print(json.dumps(report, ensure_ascii=False))
        return
    mark = "ÉCHEC" if report.get("errors") else "OK"
    lines = [f"{mark:<6}{title}", *(f"      {d}" for d in details or [])]
    lines += [f"      erreur : {e}" for e in report.get("errors", [])]
    lines += [f"      attention : {w}" for w in report.get("warnings", [])]
    print("\n".join(lines))
