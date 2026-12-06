"""Gardes de la porte d'une session : fichiers rendus à l'agent sans suivre ses liens, configuration
d'OpenCode du projet neutralisée (opencode.json, .opencode) et remise si l'agent la retire.

Écrit par la porte, souvent en root : aucun lien symbolique posé par l'agent n'est suivi (lchown, O_NOFOLLOW),
sinon il ferait donner ou modifier par la porte un fichier hors de la mission (état git, lancement).
Rien ici n'est commité dans la mission : l'usage local du projet reste libre. Bibliothèque standard seulement.
"""

import os
import shutil
from pathlib import Path

from repo import Repo, log

LAUNCH_ENV = "AGENT_LAUNCH"  # pod à deux conteneurs sans root : dossier de lancement d'OpenCode


def give(path: Path, user: str) -> None:
    """Rend les fichiers de la mission à l'agent (la porte, en root, vient de les écrire).

    Un lien symbolique posé par l'agent est changé lui-même, jamais sa cible, et la porte ne descend pas dans
    un dossier lié : sinon, un lien vers l'état git (ou tout autre fichier) le donnerait à l'agent."""
    import pwd  # Linux seulement (porte de la session)
    account = pwd.getpwnam(user)
    os.chown(path, account.pw_uid, account.pw_gid, follow_symlinks=False)
    if path.is_symlink():
        return
    for folder, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            os.chown(os.path.join(folder, name), account.pw_uid, account.pw_gid, follow_symlinks=False)


# Configuration d'OpenCode lue dans le projet et ses dossiers parents. OpenCode 2.x les charge même avec
# OPENCODE_DISABLE_PROJECT_CONFIG (vérifié avec 2.4.3), et leurs règles passent après celles de la porte : un
# opencode.json, un .opencode/opencode.json ou un agent .opencode/agents/*.md écrit dans la mission lèverait les
# limites du shell. La porte les remplace par des gardes à root, que l'agent ne peut ni changer, ni renommer, ni
# supprimer : dossier de la mission à root en 1777 (sticky : chacun ne touche qu'à ses fichiers), espace à root
# en 755, opencode.json(c) vides, .opencode à root en lecture seule dont seules les commandes (gabarits de
# messages, sans droits) sont gardées. Rien de cela n'est validé : chemins suivis marqués skip-worktree, gardes
# ignorées (info/exclude de l'état git).
PROJECT_CONFIG = ("opencode.json", "opencode.jsonc")
OPENCODE_KEPT = ("commands", "command")


def guard(repo: Repo) -> list[str]:
    """Gardes de la configuration du projet (voir PROJECT_CONFIG) ; renvoie les chemins retirés de l'espace."""
    work, removed = repo.work, []
    if not work.is_dir():
        return removed
    for name in PROJECT_CONFIG:
        target = work / name
        if target.is_symlink() or target.is_file():
            if target.is_symlink() or target.stat().st_size > 64 or target.read_bytes().strip() != b"{}":
                removed.append(name)
                target.unlink()
        elif target.exists():
            removed += [p.relative_to(work).as_posix() for p in target.rglob("*") if not p.is_dir()]
            shutil.rmtree(target)
        if not os.path.lexists(target):  # sans suivre un lien posé entre-temps par l'agent
            with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644), "w",
                      encoding="utf-8") as out:
                out.write("{}\n")
    folder = work / ".opencode"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        removed.append(".opencode")
        folder.unlink()
    folder.mkdir(exist_ok=True)
    if folder.is_symlink():  # lien posé entre-temps par l'agent : la porte n'en vide pas la cible
        raise RuntimeError(".opencode remplacé par un lien pendant la pose des gardes")
    for item in list(folder.iterdir()):
        if item.name in OPENCODE_KEPT and item.is_dir() and not item.is_symlink():
            for inner in sorted(item.rglob("*"), reverse=True):
                if inner.is_symlink() or not (inner.is_dir() or inner.is_file()):
                    removed.append(inner.relative_to(work).as_posix())
                    inner.unlink()
            continue
        if item.is_dir() and not item.is_symlink():
            removed += [p.relative_to(work).as_posix() for p in item.rglob("*") if not p.is_dir()]
            shutil.rmtree(item)
        else:
            removed.append(item.relative_to(work).as_posix())
            item.unlink()
    if repo.state.is_dir():
        tracked = set(repo.run("ls-files", "-z", "--", *PROJECT_CONFIG, ".opencode", check=False).stdout.split("\0")) - {""}
        hidden = sorted(tracked & (set(removed) | set(PROJECT_CONFIG)))
        if hidden:
            repo.run("update-index", "--skip-worktree", "--", *hidden, check=False)
        exclude = repo.state / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        wanted = [f"/{name}" for name in PROJECT_CONFIG]
        lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.is_file() else []
        if any(line not in lines for line in wanted):
            exclude.write_text("\n".join(lines + [w for w in wanted if w not in lines]) + "\n", encoding="utf-8")
    if repo.agent and os.geteuid() == 0:  # gardes à root ; le reste de la mission à l'agent
        for item in [folder, *folder.rglob("*")]:
            os.chown(item, 0, 0, follow_symlinks=False)
            if not item.is_symlink():  # chmod suit les liens
                item.chmod(0o755 if item.is_dir() else 0o644)
        for name in PROJECT_CONFIG:
            os.chown(work / name, 0, 0, follow_symlinks=False)
            if not (work / name).is_symlink():
                (work / name).chmod(0o644)
        os.chown(work, 0, 0)
        work.chmod(0o1777)
        os.chown(work.parent, 0, 0)
        work.parent.chmod(0o755)
    elif os.environ.get(LAUNCH_ENV):
        # Sans root : gardes à la porte en lecture seule pour le groupe ; mission et espace au groupe de la session
        # (porte et agent). L'agent peut supprimer une garde et la recréer : la porte la remet (guards_intact).
        guarded = [(folder, 0o755), *((work / name, 0o644) for name in PROJECT_CONFIG)]
        for item, mode in guarded + [(work, 0o2775), (work.parent, 0o2775)]:
            chmod_nofollow(item, mode)
    if removed:
        log("configuration_projet_retiree", chemins=removed[:20], total=len(removed))
    return removed


def chmod_nofollow(path: Path, mode: int) -> None:
    """chmod sans suivre un lien que l'agent aurait posé entre-temps (sinon la porte changerait les droits de sa
    cible : état git, lancement) ; sans effet sur un partage Azure Files (SMB), dont les droits sont fixés au montage."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # NONBLOCK : tube nommé de l'agent
    except OSError:
        return
    try:
        os.fchmod(fd, mode)
    except OSError:
        pass
    finally:
        os.close(fd)


def guards_intact(work: Path) -> bool:
    """Gardes de la configuration du projet toujours en place (vérifié à chaque tour de la sauvegarde automatique) :
    sans root, l'agent peut les supprimer et les recréer, la porte les remet aussitôt (voir guard)."""
    try:
        for name in PROJECT_CONFIG:
            target = work / name
            if target.is_symlink() or not target.is_file() or target.stat().st_size > 64 \
                    or target.read_bytes().strip() != b"{}":
                return False
        folder = work / ".opencode"
        if folder.is_symlink() or not folder.is_dir():
            return False
        return all(item.name in OPENCODE_KEPT and item.is_dir() and not item.is_symlink() for item in folder.iterdir())
    except OSError:
        return False


def hand_over(repo: Repo) -> None:
    """Fichiers de la mission à l'agent, puis gardes de la configuration du projet."""
    if repo.agent:
        give(repo.work, repo.agent)
    guard(repo)
