"""Réglage VS Code d'un dossier : un sous-agent peut en lancer un autre (.vscode/settings.json).

Sans lui, le workflow lancé par l'agent orientation ne confie pas ses étapes complexes (stage-expert). Lu par
mission.py (init, upgrade) et par scripts/install.py (installation dans un projet).
"""

import re
from pathlib import Path

SETTING = "chat.subagents.allowInvocationsFromSubagents"
FILE = Path(".vscode") / "settings.json"
# Blancs et commentaires, admis dans settings.json (JSON avec commentaires).
SKIP = r"(?:\s|//[^\n]*(?:\n|$)|/\*.*?\*/)*"


def enable(folder: Path, write: bool = True) -> str:
    """present (déjà réglé, même à false : choix de l'utilisateur, gardé), absent (à blanc), ecrit, ou illisible (fichier
    laissé tel quel). Le réglage s'insère en tête : commentaires et autres réglages gardés."""
    path = Path(folder) / FILE
    try:
        raw = path.read_bytes() if path.is_file() else b""
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return "illisible"
    if re.search(rf'"{re.escape(SETTING)}"\s*:', text):
        return "present"
    if not text.lstrip("\ufeff").strip():
        text = "{\n}\n"
    start = re.match(rf"\ufeff?{SKIP}\{{", text, re.S)
    if not start:
        return "illisible"
    if not write:
        return "absent"
    newline = "\r\n" if "\r\n" in text else "\n"
    rest = text[start.end():]
    comma = "" if re.match(rf"{SKIP}\}}", rest, re.S) else ","
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f'{text[:start.end()]}{newline}  "{SETTING}": true{comma}{rest}'.encode("utf-8"))
    return "ecrit"
