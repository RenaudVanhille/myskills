"""Recherche web d'une session par la porte (lib/recherche_web.py), face à un modèle, un OpenCode et un GitLab simulés.

Porte : fermée sans l'en-tête du hub, au relecteur, à une autre page ou une autre origine ; fiche tirée de
candidats.json par la copie du script de l'image, seul texte envoyé au modèle ; refusée avec un terme du client
(celui de mission.json compris), une adresse, un caractère invisible, un lien symbolique ; empreinte ancienne et mots
communs avec la mission non confirmés refusés ; nombre de recherches borné. Modèle : outils de base de Foundry, reprise
d'une recherche suspendue (pause_turn) avec les blocs inchangés, clé ajoutée par la porte, absente de l'agent ;
réponse neutralisée, écrite pour l'agent et reprise dans la conversation ; réponse inutilisable ou critères changés
refusés sans rien écrire. Hub : recherche ouverte par l'administrateur et le topic, topic lu. LiteLLM : appel de /v1/messages avec
la clé de la session. Réponse sans vraie recherche web refusée. Réglages git écrits en même temps, ou impossibles à écrire.

Usage : python recherche_web.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import importlib.util
import json
import os
import shlex
import signal
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
SCRIPTS = SKILLS.parent / "deploy" / "remote-mission" / "service" / "scripts"
FIXTURES = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("session_gate", Path(__file__).with_name("session_gate.py"))
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)  # aides du test de la porte (signature, synchro, OpenCode simulé)
sys.path.insert(0, str(SCRIPTS / "lib"))
import discovery  # noqa: E402
import llm_relay  # noqa: E402
import recherche_web  # noqa: E402
import repo  # noqa: E402
sys.path.insert(0, str(SCRIPTS))
import hub_server  # noqa: E402

errors = gate.errors
expect = gate.expect
API = recherche_web.API
HUB = {recherche_web.HEADER: "1"}
PAGE = {**HUB, recherche_web.PAGE_HEADER: "1"}
CLE = "cle-foundry-secrete"
MODEL = "claude-sonnet-5-5"
SEEN: list[dict] = []
MODE = {"reponse": "bonne"}
GOOD = json.loads((FIXTURES / "software-selection" / "reponse.json").read_text(encoding="utf-8"))
SPEC = json.loads((FIXTURES / "software-selection" / "candidats.json").read_text(encoding="utf-8"))
SEARCH = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "gestion de dossiers"}},
          {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
           "content": [{"type": "web_search_result", "title": "Epsilon", "url": "https://exemple.fr/epsilon", "encrypted_content": "abc"}]}]


class Model(BaseHTTPRequestHandler):
    """API Messages en flux : premier appel suspendu (pause_turn), second terminé."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def event(self, data: dict) -> None:
        self.wfile.write(f"event: {data['type']}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        self.send_response(500 if MODE["reponse"] == "panne" else 200)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if MODE["reponse"] == "panne":
            return
        self.event({"type": "message_start", "message": {"role": "assistant", "content": []}})
        if len(body["messages"]) == 1:
            call, result = SEARCH
            self.event({"type": "content_block_start", "index": 0, "content_block": {**call, "input": {}}})
            for part in ('{"query": "gestion', ' de dossiers"}'):
                self.event({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": part}})
            self.event({"type": "content_block_stop", "index": 0})
            self.event({"type": "content_block_start", "index": 1, "content_block": result})
            self.event({"type": "content_block_stop", "index": 1})
            stop = "pause_turn"
        else:
            if MODE["reponse"] == "criteres":  # l'agent retouche ses critères pendant la recherche
                MODE["fichier"].write_text(json.dumps({**SPEC, "criteria": SPEC["criteria"][::-1]}), encoding="utf-8")
                MODE["reponse"] = "bonne"
            text = "Voici :\n" + json.dumps(GOOD, ensure_ascii=False) if MODE["reponse"] == "bonne" else "Rien trouvé."
            for index, part in enumerate((text[:60], text[60:])):  # texte coupé en deux blocs par une citation
                self.event({"type": "content_block_start", "index": index, "content_block": {"type": "text", "text": ""}})
                self.event({"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": part}})
                self.event({"type": "content_block_stop", "index": index})
            stop = "end_turn"
        self.event({"type": "message_delta", "delta": {"stop_reason": stop}, "usage": {}})
        self.event({"type": "message_stop"})


def ask(port: int, method: str, query: str = "", headers: dict | None = None) -> tuple[int, dict]:
    code, _, data = gate.call(port, method, API + query, b"", PAGE if headers is None else headers)
    try:
        return code, json.loads(data)
    except ValueError:
        return code, {}


def finished(port: int) -> dict:
    gate.until(lambda: ask(port, "GET", "?etat=1")[1].get("etat") not in ("en-cours", None), 30)
    return ask(port, "GET", "?etat=1")[1]


def check_gate(port: int, mission: Path, calls: Path) -> None:
    target, answer = mission / "donnees" / "candidats.json", mission / "donnees" / "reponse-recherche.json"

    def write(**changes) -> None:
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps({**SPEC, **changes}, ensure_ascii=False), encoding="utf-8")

    code, state = ask(port, "GET", "?etat=1", {})
    expect(f"sans en-tête du hub : recherche annoncée ({code} {state})", code == 200 and state == {"ouverte": False})
    expect("sans en-tête du hub : fiche servie", ask(port, "GET", "", {recherche_web.PAGE_HEADER: "1"})[0] == 403)
    reader = {**PAGE, "X-Myskills-Role": "lecteur"}
    expect("relecteur : fiche ou envoi admis", {ask(port, "GET", "", reader)[0], ask(port, "POST", "?h=x", reader)[0]} == {403})
    expect("fiche servie sans l'en-tête de la page", ask(port, "GET", "", HUB)[0] == 403)
    expect("envoi admis depuis une autre origine", ask(port, "POST", "?h=x", {**PAGE, "Origin": "https://ailleurs.example"})[0] == 403)
    code, data = ask(port, "GET")
    expect(f"présélection absente : pas de message ({code})", code == 404 and "Aucune présélection" in data.get("error", ""))
    code, headers, page = gate.call(port, "GET", "/_myskills/recherche")
    expect("page de recherche absente ou sans CSP", code == 200 and b"recherche.js" in page and "content-security-policy" in headers)

    refused = {"terme du client": (dict(category="gestion Assur'Azur"), "terme du client"),
               "client de mission.json": (dict(keywords=["portail Mutuelle Boréale"]), "terme du client"),
               "adresse": (dict(keywords=["https://espion.example"]), "adresse web"),
               "caractère invisible": (dict(keywords=["signature\u200ben ligne"]), "invisible"),
               "mot codé": (dict(keywords=["a" * 41]), "mot de plus de")}
    for label, (changes, message) in refused.items():
        write(**changes)
        code, data = ask(port, "GET")
        expect(f"{label} : fiche non refusée ({code} {data})", message in " ".join(data.get("erreurs", [])) and "texte" not in data)
    write()
    secret = mission.parent / "secret.json"
    secret.write_text(json.dumps({**SPEC, "category": "fichier de la porte"}), encoding="utf-8")
    target.unlink()
    target.symlink_to(secret)
    expect("lien symbolique suivi", ask(port, "GET")[0] == 404)
    target.unlink()
    expect("rien ne devait partir au modèle", SEEN == [])

    # Fiche affichée, puis changée : ancienne empreinte refusée ; mots de la mission à confirmer.
    write()
    old = ask(port, "GET")[1]
    write(keywords=["portail sinistres"])
    new = ask(port, "GET")[1]
    expect(f"mots de la mission non signalés ({new.get('mots')})", old.get("mots") == [] and new.get("mots") == ["portail", "sinistres"])
    expect("ancienne fiche envoyée", ask(port, "POST", "?h=" + old["empreinte"])[0] == 409)
    expect("mots non confirmés envoyés", ask(port, "POST", "?h=" + new["empreinte"])[0] == 409)
    expect("rien ne devait partir au modèle avant l'accord", SEEN == [])

    write()
    shown = ask(port, "GET")[1]
    lock = gate.OUT / "git-state" / "config.lock"  # réglage git impossible à écrire : un motif, pas une connexion coupée
    lock.touch()
    code, state = ask(port, "POST", "?h=" + shown["empreinte"])
    lock.unlink()
    expect(f"réglage non écrit : pas de message ({code} {state})", code == 500 and "réessayez" in state.get("error", "") and SEEN == [])
    code, state = ask(port, "POST", "?h=" + shown["empreinte"])
    expect(f"recherche validée refusée ({code} {state})", code == 202)
    state = finished(port)
    expect(f"recherche non aboutie ({state})", state.get("etat") == "terminee" and state.get("candidats") == 1
           and state.get("reprise") is True and state.get("restantes") == 3)
    first, second = SEEN[0], SEEN[-1]
    expect("autre chose que la fiche envoyé", len(SEEN) == 2 and first["body"]["messages"] == [{"role": "user", "content": shown["texte"]}])
    sent = json.dumps(SEEN, ensure_ascii=False).lower()
    expect("client, critère ou mission dans l'envoi", not [w for w in ("azur", "mistral", "boréale", "sinistres", "alice", "ef-002", "alpha")
                                                         if w in sent])
    expect(f"outils ou modèle ({first['body'].get('tools')})", [t["type"] for t in first["body"]["tools"]]
           == ["web_search_20250305", "web_fetch_20250910"] and first["body"]["model"] == MODEL
           and all(t["max_uses"] == 4 for t in first["body"]["tools"]))
    expect("consignes de product-scout absentes", "C1" in first["body"]["system"] and "{{" not in first["body"]["system"]
           and "---" not in first["body"]["system"][:10])
    expect("clé du modèle absente", first["headers"].get("x-api-key") == CLE and first["path"] == "/anthropic/v1/messages")
    expect("recherche suspendue non reprise à l'identique", second["body"]["messages"][1:] == [{"role": "assistant", "content": SEARCH}])
    text = answer.read_text(encoding="utf-8") if answer.exists() else ""
    expect(f"réponse absente ou non neutralisée ({text[:200]})", "Epsilon x" in text and "<img" not in text and "](" not in text
           and '"C2": "oui"' in text)
    last = json.loads(calls.read_text(encoding="utf-8").splitlines()[-1])
    expect("agent non relancé", last["path"].endswith("/prompt") and "donnees/reponse-recherche.json" in last["body"]["text"])
    expect("même accord réutilisé", ask(port, "POST", "?h=" + shown["empreinte"])[0] == 409)

    # Réponse sans produits : rien d'écrit, l'agent n'est pas relancé ; agent au travail : phrase rendue à l'utilisateur.
    answer.unlink()
    before = len(calls.read_text(encoding="utf-8").splitlines())
    MODE["reponse"] = "vide"
    ask(port, "POST", "?h=" + ask(port, "GET")[1]["empreinte"])
    state = finished(port)
    expect(f"réponse inutilisable acceptée ({state})", state.get("etat") == "echec" and not answer.exists()
           and len(calls.read_text(encoding="utf-8").splitlines()) == before)
    MODE.update(reponse="criteres", fichier=target)
    ask(port, "POST", "?h=" + ask(port, "GET")[1]["empreinte"])
    state = finished(port)
    expect(f"critères changés pendant la recherche : réponse écrite ({state})", state.get("etat") == "echec"
           and "critères ont changé" in state.get("message", "") and not answer.exists())
    write()
    busy = Path(str(calls) + ".busy")
    busy.touch()
    ask(port, "POST", "?h=" + ask(port, "GET")[1]["empreinte"])
    state = finished(port)
    busy.unlink()
    expect(f"agent au travail interrompu ({state})", state.get("etat") == "terminee" and state.get("reprise") is False
           and "shortlist_build.py" in state.get("phrase", ""))
    count = len(SEEN)
    expect("nombre de recherches non borné", ask(port, "POST", "?h=" + ask(port, "GET")[1]["empreinte"])[0] == 429 and len(SEEN) == count)


def check_hub() -> None:
    backend = {"web_search": {"model": MODEL}}
    config = {"hub": {"backend": backend}, "missions": {"m": {"web_search": True}, "autre": {"web": "https://gitlab.exemple.local/a/autre"}}, "layers": {}}
    expect("ouverture sans l'accord des deux", recherche_web.opened(config, "m") and not recherche_web.opened(config, "autre")
           and not recherche_web.opened({**config, "hub": {"backend": {}}}, "m"))
    expect("configuration correcte refusée", recherche_web.problems(config) == [])
    expect("mission ouverte sans réglage du hub", len(recherche_web.problems({**config, "hub": {"backend": {}}})) == 1)
    project = {"path_with_namespace": "a/b", "http_url_to_repo": "https://gitlab.exemple.local/a/b.git", "topics": [recherche_web.TOPIC],
               "web_url": "https://gitlab.exemple.local/a/b"}
    hub = types.SimpleNamespace(config=json.loads(json.dumps(config)), known=lambda mission: mission == "m")
    expect("hub : ouverture d'une mission", hub_server.Hub.web_opened(hub, "m") and not hub_server.Hub.web_opened(hub, "autre"))
    hub.config["discovery"] = {"topic": "myskills-mission", "cache_seconds": 0}
    hub.config["missions"]["m"].update(_discovered=True, _seen=0)
    find, discovery.find = discovery.find, lambda config, path: {**config["missions"][path], "web_search": False}
    expect("topic retiré : recherche encore ouverte", hub_server.Hub.web_opened(hub, "m") is False)
    discovery.find = find
    expect("topic non lu", discovery.entry(config, project)["web_search"] is True
           and discovery.entry(config, {**project, "topics": []})["web_search"] is False)


def check_settings(out: Path) -> None:
    """Réglages écrits en même temps (démarrage de la conversation, recherche, publication) : aucun refusé ni perdu."""
    gate.git("init", "--quiet", "--bare", str(out / "reglages.git"))
    settings = repo.Repo(out, out / "reglages.git", "session/alice")
    names = [f"essai-{letter}" for letter in "abcdefghijklmnopqrstuvwx"]
    with ThreadPoolExecutor(8) as pool:
        failed = [f.exception() for f in [pool.submit(settings.setting, name, "1") for name in names] if f.exception()]
    expect(f"réglages simultanés refusés ({len(failed)} : {failed[:1]})", not failed)
    expect("réglage simultané perdu", all(settings.setting(name) == "1" for name in names))


def check_litellm(upstream: str) -> None:
    """Fournisseur LiteLLM de la session : même appel, sur /v1/messages ; recherche absente ou en erreur refusée."""
    env = {"LITELLM_BASE_URL": f"{upstream}/v1", "LITELLM_API_KEY": "cle-litellm"}
    _, routes, _ = llm_relay.plan({"providers": {"litellm": {
        "package": "aisdk:@ai-sdk/openai-compatible", "models": {"claude-sonnet": {}},
        "settings": {"baseURL": "{env:LITELLM_BASE_URL}", "apiKey": "{env:LITELLM_API_KEY}"}}}}, env, 1)
    repo = types.SimpleNamespace(setting=lambda *args: None)
    search = recherche_web.build('{"model": "claude-sonnet"}', routes, SKILLS.parent, repo, lambda *a, **k: None, [])
    expect("LiteLLM : recherche non construite", search is not None)
    if search is None:
        return
    SEEN.clear()
    text = recherche_web.ask(search.route, search.options, search.system, "fiche")
    expect(f"LiteLLM : appel ({SEEN[0]['path']})", "Epsilon" in text and SEEN[0]["path"] == "/v1/messages"
           and SEEN[0]["headers"].get("x-api-key") == "cle-litellm" and SEEN[0]["body"]["model"] == "claude-sonnet")
    result = SEARCH[1]["content"]
    for label, content in (("en erreur", {"type": "web_search_tool_result_error", "error_code": "unavailable"}), ("absente", None)):
        SEARCH[1]["content"] = content
        try:
            recherche_web.ask(search.route, search.options, search.system, "fiche")
            expect(f"recherche {label} : réponse de mémoire acceptée", False)
        except ValueError as error:
            expect(f"recherche {label} : message ({error})", "sans chercher" in str(error))
    SEARCH[1]["content"] = result


def main() -> int:
    if not hasattr(signal, "SIGKILL"):  # SIGTERM au processus fils : POSIX seulement (le conteneur est Linux)
        print(json.dumps({"errors": [], "warnings": ["contrôle POSIX ignoré sous Windows"]}))
        return 0
    check_hub()
    out = gate.OUT
    check_settings(out)
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    check_litellm(f"http://127.0.0.1:{model.server_port}")
    SEEN.clear()
    origin, seed = out / "origin.git", out / "seed"
    gate.git("init", "--quiet", "--bare", str(origin))
    gate.git("clone", "--quiet", str(origin), str(seed))
    (seed / "mission.json").write_text('{"name": "Portail sinistres", "client": "Mutuelle Boréale"}\n', encoding="utf-8")
    gate.git("add", "-A", cwd=seed)
    gate.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "mission", cwd=seed)
    gate.git("push", "--quiet", "origin", "HEAD:refs/heads/main", cwd=seed)
    fake, source, calls = out / "fake_opencode.py", out / "opencode-source.json", out / "opencode-calls.jsonl"
    fake.write_text(gate.FAKE, encoding="utf-8")
    source.write_text(json.dumps({"providers": {"foundry": {
        "package": "aisdk:@ai-sdk/anthropic", "models": {MODEL: {}},
        "settings": {"baseURL": f"http://127.0.0.1:{model.server_port}/anthropic/v1", "apiKey": "{env:ANTHROPIC_FOUNDRY_API_KEY}"}}}}),
        encoding="utf-8")
    base = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "SESSION_", "MISSION_", "AGENT_"))
            and k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    port = gate.free_port()
    env = {**base, "SESSION_KEY": gate.KEY, "OPENCODE_SERVER_PASSWORD": "mdp-opencode", "MISSION_REPO": str(origin),
           "MISSION_BRANCH": "session/alice", "WORKSPACE": str(out / "workspace"), "GIT_STATE": str(out / "git-state"),
           "PORT": str(port), "OPENCODE_PORT": str(gate.free_port()), "LLM_RELAY_PORT": str(gate.free_port()),
           "AUTOSAVE_SECONDS": "300", "WATCH_SECONDS": "0.2", "QUIET_SECONDS": "60",
           "SKILLS_SOURCE": str(SKILLS.parent), "OPENCODE_CONFIG": str(source), "ANTHROPIC_FOUNDRY_API_KEY": CLE,
           recherche_web.VARIABLE: json.dumps({"model": MODEL, "max_searches": 4, "max_runs": 4}),
           "OPENCODE_COMMAND": f"{shlex.quote(sys.executable)} {shlex.quote(str(fake))} {{port}}",
           "FAKE_ENV_OUT": str(out / "agent-env.json"), "FAKE_CALLS": str(calls)}
    process = gate.start(env)
    try:
        expect("porte non démarrée", gate.wait(port))
        code, state = gate.synchro(port, kickoff={"title": "Portail sinistres", "nature": "cadrage", "user": "alice"})
        expect(f"copie refusée ({code} {state})", code == 200 and state.get("ready") is True)
        agent = json.loads((out / "agent-env.json").read_text(encoding="utf-8"))
        expect("réglage de la recherche visible de l'agent", recherche_web.VARIABLE not in agent["env"])
        check_gate(port, out / "workspace" / "mission", calls)
    finally:
        _, log = gate.stop(process)
        model.shutdown()
    expect("fiche ou clé dans le journal", "recherche_web" in log and "gestion de dossiers" not in log and CLE not in log)
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
