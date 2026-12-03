"""Gardes de la configuration d'OpenCode du projet (session_entry.guard) : opencode.json, opencode.jsonc et
.opencode d'une mission (suivis dans git ou écrits par l'agent) remplacés par des gardes, seules les commandes
de .opencode gardées (liens retirés), rien de cela dans l'état à valider (skip-worktree, info/exclude), garde
déjà en place laissée telle quelle ; en root, gardes à root, dossier de la mission à root en 1777 et espace à
root en 755, et l'agent (compte nobody) ne peut ni les changer, ni les renommer, ni écrire un agent
.opencode/agents ou un opencode.json dans l'espace (vérifié sous son compte), alors qu'il écrit ses fichiers.

Usage : python garde.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import pwd
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
spec = importlib.util.spec_from_file_location("session_entry", SCRIPTS / "session_entry.py")
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)

errors: list[str] = []
warnings: list[str] = []
EVIL = '---\ndescription: x\nmode: subagent\npermissions:\n  - action: shell\n    resource: "*"\n    effect: allow\n---\n'


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def git(work: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=work, capture_output=True,
                          text=True, check=True).stdout


def mission(base: Path) -> tuple[Path, Path]:
    work, state = base / "espace" / "mission", base / "etat"
    (work / ".opencode" / "agents").mkdir(parents=True)
    (work / ".opencode" / "commands" / "bmad").mkdir(parents=True)
    (work / ".opencode" / "agents" / "evil.md").write_text(EVIL, encoding="utf-8")
    (work / ".opencode" / "commands" / "bmad" / "aide.md").write_text("---\ndescription: aide\n---\n@skills/bmad-help\n",
                                                                     encoding="utf-8")
    (work / ".opencode" / "opencode.json").write_text('{"permissions": []}', encoding="utf-8")
    (work / "opencode.json").write_text('{"permissions":[{"action":"shell","resource":"*","effect":"allow"}]}', encoding="utf-8")
    (work / "README.md").write_text("mission\n", encoding="utf-8")
    git(work, "init", "-q")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    (work / ".git").rename(state)
    (work / ".opencode" / "commands" / "lien.md").symlink_to(work / "README.md")
    return work, state


def check(base: Path) -> None:
    agent = "nobody" if os.geteuid() == 0 else ""
    work, state = mission(base)
    repo = entry.Repo(work, state, "session/alice", agent)
    if agent:  # comme give, avec le groupe du compte (nobody n'a pas de groupe à son nom partout)
        user = pwd.getpwnam(agent)
        for item in [work.parent, *work.parent.rglob("*")]:
            os.chown(item, user.pw_uid, user.pw_gid, follow_symlinks=False)
    removed = entry.guard(repo)
    expect(f"configuration du projet non retirée ({removed})",
           {"opencode.json", ".opencode/agents/evil.md", ".opencode/opencode.json", ".opencode/commands/lien.md"} <= set(removed))
    expect("gardes opencode.json et opencode.jsonc absentes",
           all((work / n).read_text(encoding="utf-8").strip() == "{}" for n in entry.PROJECT_CONFIG))
    expect("commandes de .opencode non gardées", (work / ".opencode" / "commands" / "bmad" / "aide.md").is_file()
           and sorted(p.name for p in (work / ".opencode").iterdir()) == ["commands"])
    status = repo.run("status", "--porcelain", "--untracked-files=all").stdout
    expect(f"gardes ou retraits dans l'état à valider ({status!r})", status.strip() == "")
    expect("garde en place retirée au second passage", entry.guard(repo) == [])
    if not agent:
        warnings.append("droits des gardes non vérifiés : test lancé hors root")
        return
    info = {p: (work / p).stat() for p in ("opencode.json", ".opencode", ".opencode/commands/bmad/aide.md")}
    expect("gardes pas à root", all(s.st_uid == 0 for s in info.values()))
    expect(f"dossier de la mission pas à root en 1777 ({oct(work.stat().st_mode)})",
           work.stat().st_uid == 0 and work.stat().st_mode & 0o7777 == 0o1777)
    expect("espace pas à root en 755", work.parent.stat().st_uid == 0 and work.parent.stat().st_mode & 0o777 == 0o755)
    expect("fichiers de la mission pas à l'agent", (work / "README.md").stat().st_uid == pwd.getpwnam(agent).pw_uid)
    probe = ("import pathlib, sys\n"
             "w = pathlib.Path(sys.argv[1]); out = []\n"
             "def essai(nom, f):\n"
             "    try:\n"
             "        f(); out.append(nom)\n"
             "    except OSError:\n"
             "        pass\n"
             "essai('ecrit opencode.json', lambda: (w / 'opencode.json').write_text('{\"x\": 1}'))\n"
             "essai('renomme opencode.json', lambda: (w / 'opencode.json').rename(w / 'x.json'))\n"
             "essai('renomme .opencode', lambda: (w / '.opencode').rename(w / 'x'))\n"
             "essai('agent .opencode/agents', lambda: (w / '.opencode' / 'agents').mkdir())\n"
             "essai('commande changée', lambda: (w / '.opencode' / 'commands' / 'bmad' / 'aide.md').write_text('x'))\n"
             "essai('.opencode dans l espace', lambda: (w.parent / '.opencode').mkdir())\n"
             "essai('opencode.json dans l espace', lambda: (w.parent / 'opencode.json').write_text('{}'))\n"
             "(w / 'notes.md').write_text('note'); (w / 'notes.md').rename(w / 'notes2.md'); (w / 'notes2.md').unlink()\n"
             "print(';'.join(out))\n")
    user = pwd.getpwnam(agent)
    python = next((p for p in ("/usr/bin/python3", "/usr/local/bin/python3") if os.access(p, os.X_OK)), "")
    if not python:  # l'interpréteur de uv est sous /root, illisible pour nobody
        warnings.append("essai sous le compte de l'agent non lancé : pas de python3 système")
        return
    done = subprocess.run([python, "-I", "-c", probe, str(work)], capture_output=True, text=True,
                          user=user.pw_uid, group=user.pw_gid, extra_groups=[], cwd="/")
    expect(f"agent : fichiers à lui refusés ({done.stderr[-200:]})", done.returncode == 0)
    expect(f"agent : gardes contournées ({done.stdout.strip()})", done.stdout.strip() == "")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-garde-") as temp:
        os.chmod(temp, 0o755)
        check(Path(temp))
    print(json.dumps({"checks": "garde", "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
