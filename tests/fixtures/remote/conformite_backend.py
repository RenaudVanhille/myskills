"""Conformité d'un backend de sessions à l'interface lib/backends.Backend, jouée sur chaque backend.

Importé par backends_sessions.py (static et contrôle de forme des deux classes) et
k8s_sessions.py (avec leur plateforme simulée). Renvoie la liste des écarts, vide si conforme.
"""

import inspect

import backends

METHODS = ("all", "get", "open", "stop", "touch", "upstream", "sleep", "set_egress", "trouble")


def shape(cls) -> list[str]:
    """Forme de la classe : hérite de Backend, rien d'abstrait, signatures de l'interface, capacités cohérentes."""
    errors, name = [], cls.__name__
    if not issubclass(cls, backends.Backend):
        return [f"{name} : n'hérite pas de backends.Backend"]
    if getattr(cls, "__abstractmethods__", None):
        errors.append(f"{name} : méthodes manquantes {sorted(cls.__abstractmethods__)}")
    if not cls.kind or backends.KINDS.get(cls.kind, ("", ""))[1] != name:
        errors.append(f"{name} : kind « {cls.kind} » absent de backends.KINDS")
    for method in METHODS:
        want = list(inspect.signature(getattr(backends.Backend, method)).parameters)
        got = list(inspect.signature(getattr(cls, method)).parameters)
        if got != want:
            errors.append(f"{name}.{method} : paramètres {got} au lieu de {want}")
    for flag, method in (("can_sleep", "sleep"), ("can_set_egress", "set_egress"), ("can_ephemeral", "attach")):
        overridden = getattr(cls, method) is not getattr(backends.Backend, method)
        if bool(getattr(cls, flag)) != overridden:
            errors.append(f"{name} : {flag}={getattr(cls, flag)} mais {method} {'défini' if overridden else 'absent'}")
    return errors


def behaviour(backend, mission: str, user: str, sid: str, other: str, repo: str = "", base: str = "main") -> list[str]:
    """Cycle d'une session : ouverte, reprise sans doublon, lue, notée, relayée, endormie si possible, supprimée.
    Les enregistrements rendus sont des copies : les modifier ne change pas le backend."""
    errors, name = shape(type(backend)), type(backend).__name__
    record = backend.open(mission, user, sid, repo, base)
    if not {"id", "mission", "owner", "created"} <= set(record) or record["id"] != sid or record["owner"] != user:
        errors.append(f"{name}.open : enregistrement incomplet {sorted(record)}")
    again = backend.open(mission, user, other, repo, base)
    if again["id"] != sid:
        errors.append(f"{name}.open : seconde session pour le même utilisateur et la même mission")
    record["owner"] = "intrus"
    got = backend.get(sid)
    if not got or got["owner"] != user:
        errors.append(f"{name}.get : session introuvable ou enregistrement partagé avec l'appelant")
    if backend.get(other) is not None:
        errors.append(f"{name}.get : session fantôme {other[:6]}…")
    if sid not in {r["id"] for r in backend.all()}:
        errors.append(f"{name}.all : session absente")
    backend.touch(sid)
    if "last_used" not in (backend.get(sid) or {}):
        errors.append(f"{name}.touch : dernier usage non noté")
    target = backend.upstream(backend.get(sid))
    if not (isinstance(target.get("url"), str) and target["url"].startswith("http") and isinstance(target.get("key"), bytes)
            and isinstance(target.get("password"), str)):
        errors.append(f"{name}.upstream : {{url, password, key}} attendu")
    if backend.trouble(sid) != "":
        errors.append(f"{name}.trouble : blocage annoncé pour une session saine")
    if backend.can_sleep:
        backend.sleep(sid)
        if (backend.get(sid) or {}).get("awake") is not False:
            errors.append(f"{name}.sleep : session toujours active")
    else:
        try:
            backend.sleep(sid)
            errors.append(f"{name}.sleep : accepté sans can_sleep")
        except NotImplementedError:
            pass
    if not backend.stop(sid):
        errors.append(f"{name}.stop : session existante non signalée")
    if backend.get(sid) is not None or sid in {r["id"] for r in backend.all()}:
        errors.append(f"{name}.stop : session toujours listée")
    return errors
