"""Télémétrie LLM facultative des sessions : métadonnées de suivi envoyées à LiteLLM en en-têtes.

Désactivée par défaut. Activée par hub.backend.telemetry.litellm, elle ne porte que des métadonnées
(session, mission, utilisateur pseudonymisé par défaut, étiquettes fixes), jamais le contenu de la
mission en plus de ce que l'agent envoie déjà au LLM, et ne crée aucun flux : les en-têtes partent
avec les appels qu'OpenCode fait déjà à LiteLLM. LiteLLM les range dans ses journaux de dépenses
(x-litellm-session-id, x-litellm-tags, x-litellm-spend-logs-metadata) et ses rappels éventuels.

Côté hub : session_env() donne la variable LLM_TELEMETRY de la session (JSON). Côté session :
opencode_config() ajoute les en-têtes au fournisseur LiteLLM d'une copie de la configuration
d'OpenCode ; la configuration d'origine n'est pas modifiée.
"""

import json
import re

VARIABLE = "LLM_TELEMETRY"
PROVIDER = "litellm"
TAG = re.compile(r"^[\w.:/@-]{1,80}$")


def user_label(mode: str, user: str, derive) -> str | None:
    """Utilisateur tel qu'envoyé : pseudonyme stable (défaut, HMAC de la clé du hub), identifiant ou rien."""
    if mode == "aucun":
        return None
    if mode == "identifiant":
        return user
    return "u-" + derive("telemetrie", user)[:16]


def session_env(backend: dict, mission: str, user: str, sid: str, derive) -> dict:
    """Variable LLM_TELEMETRY de la session, ou rien si la télémétrie n'est pas activée."""
    options = backend.get("telemetry") or {}
    if not options.get("litellm"):
        return {}
    metadata = {"service": "myskills", "mission": mission, "session": sid}
    label = user_label(options.get("user", "pseudonyme"), user, derive)
    if label:
        metadata["utilisateur"] = label
    tags = ["myskills", f"mission:{mission}", *options.get("tags", [])]
    spec = {"session_id": sid, "tags": [t for t in tags if TAG.match(t)], "metadata": metadata}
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


def opencode_config(config: dict, raw: str) -> tuple[dict | None, list[str]]:
    """Copie de la configuration d'OpenCode avec les en-têtes au fournisseur LiteLLM : (configuration, avertissements).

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
    extra = headers(spec)
    if not extra:
        return None, [f"{VARIABLE} sans métadonnée valable : télémétrie désactivée"]
    copy = json.loads(json.dumps(config))
    target = copy["providers"][PROVIDER]
    target["headers"] = {**(target.get("headers") or {}), **extra}
    return copy, []
