"""install.py sync suit la dernière release publiée, sans réseau : l'API GitHub est simulée.

Usage : python sync_release.py RACINE_DU_DEPOT ; code 0 si tout tient, 1 sinon (écarts sur la sortie d'erreur)."""

import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("install", Path(sys.argv[1]) / "scripts" / "install.py")
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)
problems, calls = [], []


def expect(label: str, ok: bool) -> None:
    if not ok:
        problems.append(label)


def github(releases: bool):
    def http_get(url, accept, token):
        calls.append(url)
        if url.endswith("/releases/latest"):
            if not releases:
                raise install.Failure("GitHub 404")
            return json.dumps({"tag_name": "v3.4.0"}).encode()
        return url.rsplit("/", 1)[-1].ljust(40, "0")[:40].encode()  # sha factice tiré de la référence
    return http_get


class Args:
    source = repo = ref = sha = None
    dry_run = True


install.token = lambda: None
install.http_get = github(True)

warnings = []
_, info = install.resolve_source(Args(), {}, warnings)
expect("défaut : dernière release", info["ref"] == "latest" and info["release"] == "v3.4.0" and not info["pinned"])
expect("défaut : commit du tag", calls[-1].endswith("/commits/v3.4.0"))

warnings = []
_, info = install.resolve_source(Args(), {"source": {"repo": "o/r", "ref": "main", "sha": "x"}}, warnings)
expect("ancienne installation sur main : passe à la release", info["release"] == "v3.4.0")
expect("ancienne installation sur main : averti", any("--ref main" in w for w in warnings))

args = Args()
args.ref = "main"
_, info = install.resolve_source(args, {}, [])
expect("--ref main : pointe gardée", info["ref"] == "main" and info["pinned"] and calls[-1].endswith("/commits/main"))
_, info = install.resolve_source(Args(), {"source": {"repo": "o/r", "ref": "main", "pinned": True, "sha": "x"}}, [])
expect("--ref main repris aux synchros suivantes", info["ref"] == "main" and info["pinned"])

install.http_get = github(False)
warnings = []
_, info = install.resolve_source(Args(), {}, warnings)
expect("sans release : main et avertissement",
       calls[-1].endswith("/commits/main") and any("aucune release" in w for w in warnings))

for problem in problems:
    print(f"écart : {problem}", file=sys.stderr)
sys.exit(1 if problems else 0)
