"""Mission copiée ailleurs : le chemin absolu du vault noté dans workflow.json ne vaut plus.

journal.py reprend le vault de la mission (relocate_vault) au lieu d'échouer ou d'écrire ailleurs, et le
note dans workflow.json. Usage : python vault_deplace.py SKILLS DOSSIER ; rapport JSON, code 1 si un
contrôle échoue.
"""

import json
import subprocess
import sys
from pathlib import Path

skills, out = Path(sys.argv[1]), Path(sys.argv[2]) / "m"
errors: list[str] = []
run = lambda *args: subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8")
run(skills / "mission-workspace" / "scripts" / "mission.py", "init", out, "--nature", "avant-vente", "--name", "X", "--no-git")
state_path = next(out.rglob("workflow.json"))
state = json.loads(state_path.read_text(encoding="utf-8"))
state["memory"]["vault"] = "/tmp/myskills-creation-absent/vault"
state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
done = run(skills / "decision-log" / "scripts" / "journal.py", "start", state_path.parent, "documents")
if done.returncode:
    errors.append(f"journal.py start : code {done.returncode} {done.stdout[-300:]}")
vault = json.loads(state_path.read_text(encoding="utf-8"))["memory"]["vault"]
if Path(vault).resolve() != (out / "vault").resolve():
    errors.append(f"vault non repris : {vault}")
print(json.dumps({"checks": "vault-deplace", "errors": errors, "warnings": []}, ensure_ascii=False))
sys.exit(1 if errors else 0)
