"""Télémétrie LLM facultative des sessions : métadonnées en en-têtes et traces LiteLLM Lens, vers LiteLLM seul.

Désactivée par défaut, réglée par hub.backend.telemetry :

- litellm : métadonnées de suivi (session, mission, utilisateur pseudonymisé par défaut, étiquettes)
  en en-têtes des appels qu'OpenCode fait déjà à LiteLLM (x-litellm-session-id, x-litellm-tags,
  x-litellm-spend-logs-metadata), rangées dans les journaux de dépenses. Aucun contenu en plus.
- lens : plugin OpenCode de LiteLLM Lens (litellm-lens-opencode, MIT, épinglé dans l'image) qui
  envoie chaque tour en trace : prompt, réponse, appels de modèle et d'outils AVEC LEUR CONTENU
  (fichiers lus, sorties de commandes). Envoyé à la passerelle LiteLLM des sessions (LITELLM_BASE_URL, même
  hôte que les appels de modèle : aucun nouveau flux) ou, avec lens_url, à l'adresse de Lens quand LiteLLM ne la
  sert pas (un hôte de plus, en https seulement), toujours avec la clé des sessions et par le relais de la porte.

Côté hub : session_env() donne la variable LLM_TELEMETRY de la session (JSON). Côté session :
opencode_config() ajoute en-têtes et plugin à une copie de la configuration d'OpenCode ; la
configuration d'origine n'est pas modifiée.
"""

import json
import re

VARIABLE = "LLM_TELEMETRY"
PROVIDER = "litellm"
TAG = re.compile(r"^[\w.:/@-]{1,80}$")
LENS_MAX = 200_000


def user_label(mode: str, user: str, derive) -> str | None:
    """Utilisateur tel qu'envoyé : pseudonyme stable (défaut, HMAC de la clé du hub), identifiant ou rien."""
    if mode == "aucun":
        return None
    if mode == "identifiant":
        return user
    return "u-" + derive("telemetrie", user)[:16]


def session_env(backend: dict, mission: str, user: str, sid: str, derive) -> dict:
    """Variable LLM_TELEMETRY de la session, ou rien si aucune télémétrie n'est activée."""
    options = backend.get("telemetry") or {}
    if not options.get("litellm") and not options.get("lens"):
        return {}
    spec: dict = {}
    if options.get("litellm"):
        metadata = {"service": "myskills", "mission": mission, "session": sid}
        label = user_label(options.get("user", "pseudonyme"), user, derive)
        if label:
            metadata["utilisateur"] = label
        tags = ["myskills", f"mission:{mission}", *options.get("tags", [])]
        spec.update(session_id=sid, tags=[t for t in tags if TAG.match(t)], metadata=metadata)
    if options.get("lens"):
        spec["lens"] = {"max_content": int(options.get("lens_max_content", LENS_MAX))}
        if options.get("lens_url"):
            spec["lens"]["url"] = str(options["lens_url"])
    return {VARIABLE: json.dumps(spec, ensure_ascii=True, separators=(",", ":"))}


def headers(spec: dict) -> dict:
    """En-têtes LiteLLM tirés de LLM_TELEMETRY (ASCII seulement, valeurs bornées)."""
    out = {}
    if re.match(r"^[\w-]{1,64}$", str(spec.get("session_id", ""))):
        out["x-litellm-session-id"] = spec["session_id"]
    tags = [t for t in spec.get("tags", []) if isinstance(t, str) and TAG.match(t)]
    if tags:
        out["x-litellm-tags"] = ",".join(tags)
    metadata = {k: v for k, v in (spec.get("metadata") or {}).items()
                if isinstance(k, str) and isinstance(v, str) and len(v) <= 200}
    if metadata:
        out["x-litellm-spend-logs-metadata"] = json.dumps(metadata, ensure_ascii=True, separators=(",", ":"))
    return out


def opencode_config(config: dict, raw: str, lens_plugin: str = "", gateway: str = "") -> tuple[dict | None, list[str]]:
    """Copie de la configuration d'OpenCode avec en-têtes et plugin Lens : (configuration, avertissements).

    lens_plugin : dossier du plugin dans l'image (vide : absent) ; gateway : adresse de LiteLLM des sessions.
    None si rien n'est à changer (variable absente ou illisible, pas de fournisseur LiteLLM)."""
    if not raw:
        return None, []
    try:
        spec = json.loads(raw)
    except ValueError:
        return None, [f"{VARIABLE} illisible : télémétrie désactivée"]
    provider = (config.get("providers") or {}).get(PROVIDER)
    if not isinstance(spec, dict) or not isinstance(provider, dict):
        return None, [f"{VARIABLE} ignorée : pas de fournisseur « {PROVIDER} » dans la configuration d'OpenCode"]
    copy, warnings, changed = json.loads(json.dumps(config)), [], False
    extra = headers(spec)
    if extra:
        target = copy["providers"][PROVIDER]
        target["headers"] = {**(target.get("headers") or {}), **extra}
        changed = True
    lens = spec.get("lens")
    if isinstance(lens, dict):
        if lens.get("url"):  # Lens hors de LiteLLM : https seulement (pas de repli sur la passerelle)
            gateway = str(lens["url"]) if str(lens["url"]).startswith("https://") else ""
        if not lens_plugin:
            warnings.append("traces Lens demandées mais plugin absent de l'image (LENS_PLUGIN) : non envoyées")
        elif not gateway.startswith(("https://", "http://127.0.0.1", "http://localhost", "http://llm-simule")):
            warnings.append("traces Lens demandées sans adresse sûre (LITELLM_BASE_URL ou lens_url en https) : non envoyées")
        else:
            limit = lens.get("max_content")
            plugin = {"package": lens_plugin, "options": {
                "url": gateway, "maxContentLength": limit if isinstance(limit, int) and limit > 0 else LENS_MAX}}
            copy["plugins"] = [p for p in copy.get("plugins") or [] if p.get("package") != lens_plugin] + [plugin]
            changed = True
    if not changed and not warnings:
        warnings.append(f"{VARIABLE} sans réglage valable : télémétrie désactivée")
    return (copy if changed else None), warnings
