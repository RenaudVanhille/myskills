"""Télémétrie LLM facultative des sessions (lib/telemetrie.py, session_entry.apply_telemetry).

Désactivée par défaut (aucune variable, configuration d'OpenCode inchangée) ; activée : en-têtes
LiteLLM (session, étiquettes, métadonnées) ajoutés au seul fournisseur LiteLLM d'une copie de la
configuration, hors de l'espace et en lecture seule, l'original intact ; utilisateur pseudonymisé
par défaut (stable, sans l'identifiant), en clair ou absent sur demande ; étiquette invalide
écartée ; configuration Foundry (sans LiteLLM) laissée telle quelle avec un avertissement ;
variable retirée de l'environnement de l'agent ; traces Lens : plugin de l'image ajouté avec l'adresse
de LiteLLM et la clé des sessions en variable seulement, refusées sans plugin ou vers LiteLLM en http.

Usage : python telemetrie.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
REMOTE = SKILLS.parent / "deploy" / "remote-mission"
SCRIPTS = REMOTE / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
os.environ.setdefault("SESSION_KEY", "k" * 40)
import session_entry  # noqa: E402
import telemetrie  # noqa: E402

errors: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def derive(purpose: str, value: str) -> str:
    return f"{purpose}-{value}".encode().hex().upper() * 2


def main() -> int:
    out = Path(tempfile.mkdtemp(prefix="myskills-telemetrie-"))
    try:
        sid = "a" * 32
        expect("télémétrie active par défaut", telemetrie.session_env({}, "archi/demo", "alice", sid, derive) == {})
        expect("télémétrie active avec litellm: false",
               telemetrie.session_env({"telemetry": {"litellm": False}}, "archi/demo", "alice", sid, derive) == {})
        backend = {"telemetry": {"litellm": True, "tags": ["equipe:archi", "mauvaise étiquette"]}}
        values = telemetrie.session_env(backend, "archi/demo", "alice", sid, derive)
        spec = json.loads(values.get(telemetrie.VARIABLE, "{}"))
        expect("session ou mission absente", spec.get("session_id") == sid and spec["metadata"].get("mission") == "archi/demo")
        expect("étiquettes", spec.get("tags") == ["myskills", "mission:archi/demo", "equipe:archi"])
        pseudo = spec["metadata"].get("utilisateur", "")
        expect("utilisateur non pseudonymisé", pseudo.startswith("u-") and "alice" not in json.dumps(spec))
        again = json.loads(telemetrie.session_env(backend, "archi/autre", "alice", "b" * 32, derive)[telemetrie.VARIABLE])
        expect("pseudonyme instable d'une session à l'autre", again["metadata"]["utilisateur"] == pseudo)
        clear = json.loads(telemetrie.session_env({"telemetry": {"litellm": True, "user": "identifiant"}},
                                                  "archi/demo", "alice", sid, derive)[telemetrie.VARIABLE])
        expect("identifiant demandé absent", clear["metadata"].get("utilisateur") == "alice")
        none = json.loads(telemetrie.session_env({"telemetry": {"litellm": True, "user": "aucun"}},
                                                 "archi/demo", "alice", sid, derive)[telemetrie.VARIABLE])
        expect("utilisateur envoyé malgré user: aucun", "utilisateur" not in none["metadata"])

        original = REMOTE / "dev" / "opencode.litellm.json"
        before = original.read_text(encoding="utf-8")
        generated = out / "genere"
        generated.mkdir()
        env = {"OPENCODE_CONFIG": str(original)}
        session_entry.apply_telemetry(env, generated)
        expect("configuration changée sans télémétrie", env == {"OPENCODE_CONFIG": str(original)} and not any(generated.iterdir()))

        env = {"OPENCODE_CONFIG": str(original), telemetrie.VARIABLE: values[telemetrie.VARIABLE]}
        session_entry.apply_telemetry(env, generated)
        expect("variable de télémétrie laissée à l'agent", telemetrie.VARIABLE not in env)
        target = Path(env["OPENCODE_CONFIG"])
        expect("configuration générée hors du dossier prévu", target.parent == generated)
        expect("configuration générée modifiable par l'agent", target.is_file() and (target.stat().st_mode & 0o777) == 0o644)
        config = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
        headers = config.get("providers", {}).get("litellm", {}).get("headers", {})
        expect("en-têtes LiteLLM absents", headers.get("x-litellm-session-id") == sid
               and headers.get("x-litellm-tags") == "myskills,mission:archi/demo,equipe:archi"
               and json.loads(headers.get("x-litellm-spend-logs-metadata", "{}")).get("mission") == "archi/demo")
        expect("en-têtes non ASCII", all(v.isascii() for v in headers.values()))
        expect("configuration d'origine modifiée", original.read_text(encoding="utf-8") == before)
        rest = {k: v for k, v in config.get("providers", {}).get("litellm", {}).items() if k != "headers"}
        expect("reste de la configuration changé", rest == json.loads(before)["providers"]["litellm"]
               and config.get("policies") == json.loads(before)["policies"])

        # Traces Lens : plugin de l'image ajouté, adresse de LiteLLM, clé des sessions par variable seulement.
        plugin = out / "lens"
        plugin.mkdir()
        (plugin / "index.js").write_text("export default {}\n", encoding="utf-8")
        lens_only = telemetrie.session_env({"telemetry": {"lens": True, "lens_max_content": 5000}}, "archi/demo", "alice", sid, derive)
        expect("Lens seul : métadonnées envoyées", "metadata" not in json.loads(lens_only[telemetrie.VARIABLE]))
        env = {"OPENCODE_CONFIG": str(original), telemetrie.VARIABLE: lens_only[telemetrie.VARIABLE], "LENS_PLUGIN": str(plugin),
               "LITELLM_BASE_URL": "https://litellm.exemple.local/v1", "LITELLM_API_KEY": "cle-des-sessions"}
        session_entry.apply_telemetry(env, generated)
        config = json.loads(Path(env["OPENCODE_CONFIG"]).read_text(encoding="utf-8"))
        plugins = config.get("plugins") or [{}]
        expect("plugin Lens absent ou mal réglé", plugins[-1].get("package") == str(plugin)
               and plugins[-1].get("options") == {"url": "https://litellm.exemple.local/v1", "maxContentLength": 5000})
        expect("en-têtes envoyés avec Lens seul", "headers" not in config["providers"]["litellm"])
        expect("clé Lens absente de l'environnement", env.get("LITELLM_LENS_OPENCODE_API_KEY") == "cle-des-sessions")
        expect("clé écrite dans la configuration", "cle-des-sessions" not in Path(env["OPENCODE_CONFIG"]).read_text(encoding="utf-8"))
        copy, warnings = telemetrie.opencode_config(json.loads(before), lens_only[telemetrie.VARIABLE], "", "https://litellm.exemple.local/v1")
        expect("Lens sans plugin accepté", copy is None and any("plugin absent" in w for w in warnings))
        copy, warnings = telemetrie.opencode_config(json.loads(before), lens_only[telemetrie.VARIABLE], str(plugin), "http://litellm.exemple.local/v1")
        expect("Lens vers LiteLLM en http hors de la machine accepté", copy is None and any("https" in w for w in warnings))
        # Lens sur un autre hôte que LiteLLM (lens_url) : traces vers lui, https seulement, sans repli sur LiteLLM.
        lens_url = telemetrie.session_env({"telemetry": {"lens": True, "lens_url": "https://lens.exemple.local"}},
                                          "archi/demo", "alice", sid, derive)
        expect("lens_url absent de LLM_TELEMETRY", json.loads(lens_url[telemetrie.VARIABLE])["lens"].get("url") == "https://lens.exemple.local")
        copy, warnings = telemetrie.opencode_config(json.loads(before), lens_url[telemetrie.VARIABLE], str(plugin), "https://litellm.exemple.local/v1")
        expect("traces Lens pas envoyées à lens_url", copy is not None and copy["plugins"][-1]["options"]["url"] == "https://lens.exemple.local")
        lens_http = telemetrie.session_env({"telemetry": {"lens": True, "lens_url": "http://lens.exemple.local"}}, "archi/demo", "alice", sid, derive)
        copy, warnings = telemetrie.opencode_config(json.loads(before), lens_http[telemetrie.VARIABLE], str(plugin), "https://litellm.exemple.local/v1")
        expect("lens_url en http accepté ou repli sur LiteLLM", copy is None and any("https" in w for w in warnings))

        foundry = REMOTE / "dev" / "opencode.foundry.json"
        copy, warnings = telemetrie.opencode_config(json.loads(foundry.read_text(encoding="utf-8")), values[telemetrie.VARIABLE])
        expect("configuration Foundry modifiée", copy is None and any("fournisseur" in w for w in warnings))
        copy, warnings = telemetrie.opencode_config(json.loads(before), "{pas du json")
        expect("variable illisible acceptée", copy is None and warnings)
    finally:
        shutil.rmtree(out, ignore_errors=True)
    print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
