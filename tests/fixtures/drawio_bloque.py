# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Un faux draw.io se bloque après un échec de capture : export.py l'arrête et relance, sans attendre le délai.

Usage : drawio_bloque.py DOSSIER_DU_SKILL DOSSIER_DE_TRAVAIL
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]) / "scripts"))
import export  # noqa: E402

work = Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
FAKE = """import pathlib, sys, time
seen = pathlib.Path(sys.argv[1])
seen.write_text(seen.read_text() + "x" if seen.exists() else "x")
if len(seen.read_text()) <= int(sys.argv[2]):
    print("Error: UnknownVizError", file=sys.stderr, flush=True)
    time.sleep(600)
"""
export.time.sleep = lambda seconds: None  # pas de pause entre deux essais


def attempts(name: str, failures: int) -> tuple[int, str]:
    seen, error = work / name, ""
    try:
        export.run_drawio([sys.executable, "-c", FAKE, str(seen), str(failures)], {})
    except export.ExportError as problem:
        error = str(problem)
    return len(seen.read_text()), error


start = time.monotonic()
recovered, no_error = attempts("reprise", 1)
stopped, message = attempts("abandon", 99)
print(json.dumps({"recovered": recovered, "recovered_error": no_error, "stopped": stopped,
                  "message": message, "fast": time.monotonic() - start < 60}, ensure_ascii=False))
