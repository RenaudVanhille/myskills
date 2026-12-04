"""Session sans root, porte et agent en deux conteneurs (AGENT_LAUNCH) : la porte (uid 10002) écrit le lancement
d'OpenCode, sans la clé de la session ni le jeton, dans son dossier (refusé s'il n'est pas à elle) ; agent_entry.py
(uid 10001) lance OpenCode, qui écrit avec le groupe de la session ; la porte relaie, valide ses fichiers et garde
l'état git à elle seule (illisible par l'agent) ; une garde de la configuration du projet retirée par l'agent est
remise ; à l'arrêt de la porte, OpenCode est arrêté. AGENT_LAUNCH avec AGENT_USER refusé.

Usage : python deux_conteneurs.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
Les comptes sont simulés par des uid numériques : le test demande root pour les prendre.
"""

import importlib.util
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
GATE_UID, AGENT_UID, GID = 10002, 10001, 10000
spec = importlib.util.spec_from_file_location("session_gate", Path(__file__).with_name("session_gate.py"))
gate_test = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate_test)  # aides du test de la porte (signature, synchro, OpenCode simulé)

errors: list[str] = []
warnings: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def as_user(uid: int, umask: int = 0o022) -> dict:
    def switch() -> None:
        os.setgroups([GID])
        os.setgid(GID)
        os.setuid(uid)
        os.umask(umask)
    return {"preexec_fn": switch}


def interpreter() -> str:
    """Python que les deux comptes peuvent lancer (celui de uv run est souvent sous /root) : vide si aucun."""
    for candidate in dict.fromkeys([sys.executable, getattr(sys, "_base_executable", ""), shutil.which("python3") or "",
                                    "/usr/local/bin/python3", "/usr/bin/python3"]):
        try:
            if candidate and all(subprocess.run([candidate, "-c", "pass"], capture_output=True, **as_user(uid)).returncode == 0
                                 for uid in (AGENT_UID, GATE_UID)):
                return candidate
        except OSError:  # exécutable hors d'atteinte du compte
            continue
    return ""


def text_of(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def owned(path: Path, uid: int, mode: int = 0o2775) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    os.chown(path, uid, GID)
    path.chmod(mode)
    return path


def check(out: Path) -> None:
    python = interpreter()
    if not python:
        warnings.append("pod à deux conteneurs non vérifié : aucun Python lançable par les comptes de la porte et de l'agent")
        return
    origin, seed = out / "origin.git", out / "seed"
    gate_test.git("init", "--quiet", "--bare", str(origin))
    gate_test.git("clone", "--quiet", str(origin), str(seed))
    (seed / "mission.json").write_text('{"name": "portail"}\n', encoding="utf-8")
    gate_test.git("add", "-A", cwd=seed)
    gate_test.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "mission", cwd=seed)
    gate_test.git("push", "--quiet", "origin", "HEAD:refs/heads/main", cwd=seed)
    subprocess.run(["chown", "-R", f"{GATE_UID}:{GID}", str(origin)], check=True)  # GitLab simulé, lu par la porte
    fake = out / "fake_opencode.py"
    fake.write_text(gate_test.FAKE, encoding="utf-8")
    # Volumes du pod : racines au groupe de la session (fsGroup), lancement partagé.
    workspace, git_volume, launch_volume = owned(out / "workspace", 0), owned(out / "git", 0, 0o2770), owned(out / "run", 0)
    traces = owned(out / "traces", AGENT_UID, 0o777)
    port, oc_port = gate_test.free_port(), gate_test.free_port()
    launch, state = launch_volume / "porte", git_volume / "etat"
    base = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "SESSION_", "MISSION_", "AGENT_"))}
    env = {**base, "SESSION_KEY": gate_test.KEY, "OPENCODE_SERVER_PASSWORD": "mdp-opencode", "MISSION_REPO": str(origin),
           "MISSION_BRANCH": "session/alice", "WORKSPACE": str(workspace), "GIT_STATE": str(state), "PORT": str(port),
           "OPENCODE_PORT": str(oc_port), "WATCH_SECONDS": "0.2", "QUIET_SECONDS": "0.6", "AUTOSAVE_SECONDS": "300",
           "AGENT_USER": "", "AGENT_LAUNCH": str(launch), "HOME": str(out),
           "OPENCODE_COMMAND": f"{shlex.quote(python)} {shlex.quote(str(fake))} {{port}}",
           "FAKE_ENV_OUT": str(traces / "agent-env.json"), "FAKE_CALLS": str(traces / "opencode-calls.jsonl")}

    both = subprocess.run([python, str(SCRIPTS / "session_entry.py"), "serve"], capture_output=True, text=True,
                          env={**env, "AGENT_USER": "myskills"}, timeout=60, **as_user(GATE_UID))
    expect("AGENT_LAUNCH avec AGENT_USER accepté", both.returncode == 1 and "s'excluent" in both.stdout)

    # Dossier de lancement posé d'avance par l'agent : refusé (sinon il y écrirait la configuration d'OpenCode).
    owned(launch, AGENT_UID, 0o777)
    taken = subprocess.run([python, str(SCRIPTS / "session_entry.py"), "serve"], capture_output=True, text=True,
                           env=env, timeout=60, **as_user(GATE_UID))
    expect(f"dossier de lancement de l'agent accepté ({taken.stdout[-200:]})",
           taken.returncode == 1 and "AGENT_LAUNCH refusé" in taken.stdout)
    shutil.rmtree(launch)

    gate = subprocess.Popen([python, str(SCRIPTS / "session_entry.py"), "serve"], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", **as_user(GATE_UID, 0o022))
    agent = subprocess.Popen([python, str(SCRIPTS / "agent_entry.py")], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, encoding="utf-8", env={"PATH": os.environ.get("PATH", ""), "AGENT_LAUNCH": str(launch),
                                                               "LAUNCH_POLL_SECONDS": "0.2"}, **as_user(AGENT_UID))
    mission = workspace / "mission"
    try:
        expect("porte non démarrée", gate_test.wait(port))
        code, answer = gate_test.synchro(port, publish=False)
        expect(f"copie refusée ({code} {answer})", code == 200 and answer.get("ready") is True)
        spec_file = launch / "launch.json"
        expect("lancement non écrit", spec_file.is_file())
        text = spec_file.read_text(encoding="utf-8") if spec_file.is_file() else ""
        expect("clé de la session ou jeton dans le lancement", gate_test.KEY not in text and gate_test.TOKEN not in text
               and "GIT_STATE" not in text and "UV_NO_CACHE" not in text)
        info = launch.stat()
        expect("dossier de lancement pas à la porte en 0755", info.st_uid == GATE_UID and info.st_mode & 0o777 == 0o755)
        expect("OpenCode non lancé par le conteneur de l'agent", gate_test.until(lambda: (traces / "agent-env.json").exists(), 20))
        expect("OpenCode pas sous le compte de l'agent", (traces / "agent-env.json").exists()
               and (traces / "agent-env.json").stat().st_uid == AGENT_UID)
        status, data = gate_test.request(port, "GET", "/api?x=1", gate_test.relay.sign(gate_test.KEY.encode(), "GET", "/api?x=1"))
        expect(f"requête signée non relayée ({status})", status == 200 and json.loads(data).get("path") == "/api?x=1")
        # Fichier écrit par OpenCode (groupe de la session) validé par la porte.
        expect("fichier de l'agent absent", gate_test.until(lambda: (mission / "note.md").exists()))
        expect("fichier de l'agent pas au groupe en écriture", (mission / "note.md").exists()
               and (mission / "note.md").stat().st_mode & 0o060 == 0o060)
        expect("fichier de l'agent non validé par la porte", gate_test.until(
            lambda: "note.md" in gate_test.git("--git-dir", str(state), "ls-tree", "--name-only", "HEAD")))
        info = state.stat()
        expect("état git pas à la porte seule", info.st_uid == GATE_UID and info.st_mode & 0o077 == 0)
        peek = subprocess.run(["ls", str(state)], capture_output=True, **as_user(AGENT_UID))
        expect("état git lisible par l'agent", peek.returncode != 0)
        # Garde retirée par l'agent et remplacée par une configuration à lui : remise par la porte.
        swap = ("import pathlib, sys; p = pathlib.Path(sys.argv[1]); p.unlink(); "
                "p.write_text('{\"permission\": {\"bash\": \"allow\"}}')")
        done = subprocess.run([python, "-c", swap, str(mission / "opencode.json")], capture_output=True,
                              **as_user(AGENT_UID, 0o002))
        expect(f"garde non remplaçable par l'agent : test sans objet ({done.stderr[-200:]})", done.returncode == 0)
        expect("garde retirée non remise", gate_test.until(
            lambda: text_of(mission / "opencode.json") == "{}" and (mission / "opencode.json").stat().st_uid == GATE_UID))
        agent_dir = subprocess.run(["mkdir", str(mission / ".opencode" / "agents")], capture_output=True, **as_user(AGENT_UID, 0o002))
        expect("agent du projet écrit dans .opencode", agent_dir.returncode != 0)
    finally:
        gate.send_signal(signal.SIGTERM)
        out_gate, err_gate = gate.communicate(timeout=60)
    report = json.loads(out_gate or "{}") if out_gate.strip().startswith("{") else {"errors": [out_gate + err_gate[-500:]]}
    expect(f"arrêt de la porte en erreur ({report.get('errors')})", gate.returncode == 0 and not report.get("errors"))
    expect("lancement gardé après l'arrêt de la porte", not (launch / "launch.json").exists())

    def closed() -> bool:
        try:
            gate_test.socket.create_connection(("127.0.0.1", oc_port), timeout=0.5).close()
            return False
        except OSError:
            return True
    expect("OpenCode pas arrêté avec la porte", gate_test.until(closed, 30))
    agent.send_signal(signal.SIGTERM)
    out_agent, err_agent = agent.communicate(timeout=60)
    try:
        launched = json.loads(out_agent)
    except ValueError:
        launched = {"starts": 0, "errors": [out_agent + err_agent[-300:]]}
    expect(f"lanceur de l'agent : rapport inattendu ({launched})", launched.get("starts") == 1 and launched.get("errors") == [])


def main() -> int:
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        warnings.append("pod à deux conteneurs non vérifié : comptes de la porte et de l'agent pris en root seulement")
    else:
        with tempfile.TemporaryDirectory(prefix="myskills-deux-") as temp:
            os.chmod(temp, 0o755)
            check(Path(temp))
    shutil.rmtree(gate_test.OUT, ignore_errors=True)  # dossier créé par le test de la porte à l'import
    print(json.dumps({"checks": "deux-conteneurs", "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
