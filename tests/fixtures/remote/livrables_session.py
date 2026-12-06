"""Livrables validés d'une session téléchargés en archive zip (lib/livrables.py, session_entry.py).

Mission réelle : workflow.json écrit par le format du journal (étapes validée, en revue, sautée), empreintes
calculées comme journal.py (Markdown sans les liens posés sur les exigences). Archive : fichiers des étapes
validées seulement, version validée reprise de l'historique quand le fichier a changé depuis, fichier binaire
intact, lien symbolique de l'agent jamais suivi (écarté), chemin « .. » refusé, LISEZMOI.md qui nomme les
écartés ; rien d'écrit dans la mission. Porte : route signée, zip en pièce jointe, relecteur admis en GET,
mission sans workflow : archive avec LISEZMOI seul ; bouton de l'aperçu.

Usage : python livrables_session.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import hashlib
import http.client
import importlib.util
import io
import json
import sys
import tempfile
import threading
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
import livrables  # noqa: E402
import relay  # noqa: E402
import relecteurs  # noqa: E402

KEY = "k" * 40
errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def gate_module():
    spec = importlib.util.spec_from_file_location("session_entry_livrables", SCRIPTS / "session_entry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def call(port: int, path: str, headers: dict | None = None) -> tuple[int, dict, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("GET", path, headers={relay.HEADER: relay.sign(KEY.encode(), "GET", path), **(headers or {})})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, {k.lower(): v for k, v in response.getheaders()}, data


def check(temp: Path) -> None:
    entry = gate_module()
    work, state = temp / "mission", temp / "etat"
    flow = work / "avant-vente"
    (flow / "livrables").mkdir(parents=True)
    linked = "Voir [EF-001](vault/Projets/X/Exigences/EF-001.md).\n"
    note = "Voir EF-001.\n"
    png = bytes(range(256)) * 4
    (flow / "livrables" / "exigences.md").write_text(linked, encoding="utf-8")  # liens posés après la validation
    (flow / "livrables" / "schema.png").write_bytes(png)
    (flow / "livrables" / "architecture.md").write_text("v1 validée\n", encoding="utf-8")
    (flow / "livrables" / "brouillon.md").write_text("en revue\n", encoding="utf-8")
    secret = temp / "secret.txt"
    secret.write_text("secret de la porte", encoding="utf-8")
    (flow / "livrables" / "lien.md").symlink_to(secret)
    (work / "mission.json").write_text(json.dumps({"name": "Portail sinistres", "workflows": [{"folder": "avant-vente"}]}),
                                       encoding="utf-8")
    stages = [
        {"id": "exigences", "status": "validee", "files": {"livrables/exigences.md": sha(note.encode()),
                                                           "livrables/schema.png": sha(png),
                                                           "livrables/lien.md": sha(b"secret de la porte"),
                                                           "../hors.md": sha(b"x")}},
        {"id": "architecture", "status": "validee", "files": {"livrables/architecture.md": sha("v1 validée\n".encode())}},
        {"id": "chiffrage", "status": "en-revue", "files": {"livrables/brouillon.md": sha(b"en revue\n")}},
        {"id": "planning", "status": "sautee", "files": {}},
    ]
    definition = {"stages": [{"id": "exigences", "label": "Exigences"}, {"id": "architecture", "label": "Architecture cible"}]}
    (flow / "workflow.json").write_text(json.dumps({"title": "Avant-vente", "definition": definition, "stages": stages}),
                                        encoding="utf-8")
    repo = entry.Repo(work, state, "session/test")
    repo.run("init", "--quiet")
    repo.run("symbolic-ref", "HEAD", "refs/heads/session/test")
    repo.ready.set()
    repo.commit("copie")
    (flow / "livrables" / "architecture.md").write_text("v2 non validée\n", encoding="utf-8")  # changé après validation
    repo.commit("suite")
    before = sorted(p.as_posix() for p in work.rglob("*"))

    body, counts = livrables.archive(livrables.Git(repo.run), "Portail sinistres")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        names = sorted(archive.namelist())
        read = {n: archive.read(n) for n in names}
    expect(f"fichiers de l'archive ({names})", names == ["LISEZMOI.md", "avant-vente/livrables/architecture.md",
                                                       "avant-vente/livrables/exigences.md",
                                                       "avant-vente/livrables/schema.png"])
    expect("version validée reprise de l'historique", read.get("avant-vente/livrables/architecture.md") == "v1 validée\n".encode())
    expect("Markdown aux liens posés reconnu (empreinte de journal.py)",
           read.get("avant-vente/livrables/exigences.md") == linked.encode())
    expect("fichier binaire intact", read.get("avant-vente/livrables/schema.png") == png)
    expect("lien symbolique suivi", not any(b"secret de la porte" in v for v in read.values()))
    expect("étape en revue incluse", "avant-vente/livrables/brouillon.md" not in names)
    text = read.get("LISEZMOI.md", b"").decode("utf-8")
    expect(f"LISEZMOI : étapes, origine et écartés ({text!r})",
           "Avant-vente · Exigences" in text and "Avant-vente · Architecture cible" in text
           and "changé depuis la validation" in text and "lien.md` : version validée introuvable" in text
           and "../hors.md` : chemin refusé" in text)
    expect(f"compte rendu ({counts})", counts == {"files": 3, "skipped": 2})
    expect("rien d'écrit dans la mission", sorted(p.as_posix() for p in work.rglob("*")) == before)
    expect(f"nom de fichier sûr ({livrables.filename('Portail / sinistres « 2 »')})",
           livrables.filename("Portail / sinistres « 2 »").startswith("Portail-sinistres-2-livrables-"))

    gate = entry.Gate
    gate.key, gate.repo, gate.upstream, gate.auth = KEY.encode(), repo, "http://127.0.0.1:9", ""
    server = ThreadingHTTPServer(("127.0.0.1", 0), gate)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        code, headers, data = call(port, "/_myskills/api/livrables")
        expect(f"porte : archive servie ({code})", code == 200 and headers.get("content-type") == "application/zip"
               and 'attachment; filename="Portail-sinistres-livrables-' in headers.get("content-disposition", "")
               and zipfile.is_zipfile(io.BytesIO(data)))
        code, _, _ = call(port, "/_myskills/api/livrables", {relecteurs.ROLE_HEADER: relecteurs.READER})
        expect(f"porte : relecteur refusé ({code})", code == 200)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        conn.request("GET", "/_myskills/api/livrables")
        expect("porte : requête sans signature servie", conn.getresponse().status == 401)
        conn.close()
        (work / "mission.json").write_text("{}", encoding="utf-8")
        (flow / "workflow.json").unlink()
        repo.commit("sans workflow")
        code, _, data = call(port, "/_myskills/api/livrables")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            expect("mission sans workflow : LISEZMOI seul", code == 200 and archive.namelist() == ["LISEZMOI.md"]
                   and "Aucun livrable validé" in archive.read("LISEZMOI.md").decode("utf-8"))
    finally:
        server.shutdown()
    expect("relecteur : POST refusé", not relecteurs.allowed("POST", "/_myskills/api/livrables"))
    page = (SCRIPTS.parent / "static" / "fichiers.html").read_text(encoding="utf-8")
    expect("aperçu : bouton Livrables validés", 'href="/_myskills/api/livrables" download' in page)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myskills-livrables-") as temp:
        check(Path(temp))
    print(json.dumps({"checks": "livrables", "errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
