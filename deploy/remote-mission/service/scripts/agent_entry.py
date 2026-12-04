# /// script
# requires-python = ">=3.10"
# ///
"""Lanceur d'OpenCode dans le conteneur de l'agent (pod de session à deux conteneurs, sans root).

La porte (session_entry.py, conteneur à part, seule avec la clé de la session, l'état git et le jeton de
publication) écrit dans le dossier partagé AGENT_LAUNCH, en lecture seule ici, le fichier launch.json :
commande, dossier et variables d'OpenCode. Ce lanceur l'attend, lance OpenCode sous le compte du conteneur
(masque 002 : fichiers au groupe de la session, que la porte valide), le relance s'il s'arrête ou si la porte
écrit un nouveau lancement, l'arrête si le fichier disparaît (porte arrêtée) et à SIGTERM.

Variables : AGENT_LAUNCH (/run/myskills), LAUNCH_POLL_SECONDS (1).

    uv run deploy/remote-mission/service/scripts/agent_entry.py
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

LAUNCH_FILE = "launch.json"
MAX_SPEC = 1024 * 1024


def log(event: str, **fields) -> None:
    print(json.dumps({"evenement": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


def read_spec(path: Path) -> tuple[dict | None, str]:
    """Lancement lu et contrôlé : (spec, erreur) ; (None, "") si le fichier est absent."""
    try:
        if path.stat().st_size > MAX_SPEC:
            return None, f"{path} : plus de {MAX_SPEC} octets"
        spec = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, ""
    except (OSError, ValueError) as error:
        return None, f"{path} illisible : {error}"
    errors = []
    if not isinstance(spec, dict):
        return None, f"{path} : objet attendu"
    command, env, cwd = spec.get("command"), spec.get("env"), spec.get("cwd")
    if not (isinstance(command, list) and command and all(isinstance(c, str) for c in command)):
        errors.append("command : liste de textes attendue")
    if not isinstance(cwd, str) or not cwd:
        errors.append("cwd : dossier attendu")
    if not (isinstance(env, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())):
        errors.append("env : variables textes attendues")
    if errors:
        return None, f"{path} : " + " ; ".join(errors)
    return spec, ""


def stop_child(child: subprocess.Popen | None) -> None:
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=20)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def main() -> int:
    folder = Path(os.environ.get("AGENT_LAUNCH", "/run/myskills"))
    poll = float(os.environ.get("LAUNCH_POLL_SECONDS", "1"))
    path = folder / LAUNCH_FILE
    os.umask(0o002)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    child, current, starts, errors, last_error, failed_at = None, None, 0, [], "", 0.0
    try:
        while not stop.is_set():
            spec, error = read_spec(path)
            if error and error != last_error:
                log("lancement_refuse", erreur=error[:300])
            last_error = error
            generation = spec.get("generation") if spec else None
            if spec is None or generation != current:
                if child is not None:
                    stop_child(child)
                    log("opencode_arrete", raison="lancement retiré" if spec is None else "nouveau lancement")
                child, current = None, generation if spec else None
            if spec and (child is None or child.poll() is not None) and time.monotonic() - failed_at > 5:
                if child is not None:
                    log("opencode_sorti", code=child.returncode)
                    failed_at = time.monotonic()
                    child = None
                    continue
                try:
                    child = subprocess.Popen(spec["command"], cwd=spec["cwd"], env=spec["env"])
                    starts += 1
                    log("opencode_lance", generation=generation)
                except OSError as error:
                    log("opencode_echec", erreur=str(error)[:300])
                    failed_at = time.monotonic()
            stop.wait(poll)
    finally:
        stop_child(child)
    print(json.dumps({"command": "agent", "starts": starts, "errors": errors, "warnings": []}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
