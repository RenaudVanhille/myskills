"""Page de lecture d'une session pour un relecteur invité : conversations de la mission en texte, sans script.

La porte lit les conversations et leurs messages dans l'API d'OpenCode, cette bibliothèque en fait une page HTML
échappée (texte des messages, outils appelés, fichiers joints), rechargée toute seule. markdown() en fait un document
à garder (page des fichiers et projet complet, propriétaire seul). Rien n'y permet d'écrire au
modèle : pas de formulaire, pas de script, une CSP qui n'autorise que le style de la page. Bibliothèque standard.
"""

import html
import re
import time
from urllib.parse import quote

CHAT = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
MAX_TEXT = 20000  # caractères gardés par partie de message
MAX_PAGES, MAX_EXPORT = 100, 20 * 1024 * 1024  # export : pages de 200 messages par conversation, caractères en tout
REFRESH = 15  # secondes entre deux rechargements
CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
CSS = """body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#F4F5F9;color:#111827}
header{background:#fff;border-bottom:1px solid #E6E8EF;padding:12px 20px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0;flex:1}.tag{padding:2px 8px;border-radius:999px;background:#EEF0FF;color:#3730A3;font-size:12px}
main{max-width:860px;margin:0 auto;padding:16px}nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
nav a{padding:4px 10px;border-radius:999px;background:#fff;border:1px solid #E6E8EF;color:inherit;text-decoration:none;font-size:13px}
nav a[aria-current]{background:#111827;color:#fff}.msg{background:#fff;border:1px solid #E6E8EF;border-radius:10px;padding:10px 14px;margin:10px 0}
.msg.user{border-left:4px solid #6366F1}.who{font-size:12px;color:#5F6676;margin-bottom:4px}
.text{white-space:pre-wrap;overflow-wrap:anywhere}.tool{font-size:13px;color:#5F6676}.muted{color:#5F6676;font-size:13px}
@media (prefers-color-scheme:dark){body{background:#0F1117;color:#E5E7EB}header,.msg,nav a{background:#171A23;border-color:#2A2F3B}
nav a[aria-current]{background:#E5E7EB;color:#111827}.who,.tool,.muted{color:#9AA1AE}}"""


def chats(answer: object, work: str) -> list[dict]:
    """Conversations principales de la mission (sans les sous-agents), la plus récente d'abord."""
    data = answer.get("data") if isinstance(answer, dict) else answer
    mine = [c for c in data if isinstance(c, dict) and not c.get("parentID") and CHAT.match(str(c.get("id") or ""))
            and (c.get("location") or {}).get("directory", work) == work] if isinstance(data, list) else []
    return sorted(mine, key=lambda c: -((c.get("time") or {}).get("updated") or 0))


def messages(answer: object) -> list[dict]:
    """Messages lus (réponse paginée d'OpenCode 2.x ou liste) remis dans l'ordre : (rôle, parties)."""
    data = answer.get("data") if isinstance(answer, dict) else answer
    found = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        info = item.get("info") if isinstance(item.get("info"), dict) else item
        if item.get("type") in ("user", "assistant"):  # OpenCode 2.4 : message à plat, texte ou contenu
            role = item["type"]
            content = item.get("content")
            parts = content if isinstance(content, list) else [{"type": "text", "text": str(item.get("text") or "")}]
        elif item.get("type"):  # événements de la conversation (idle, changement de modèle...) : pas des messages
            continue
        else:
            role = "user" if info.get("role") == "user" else "assistant"
            parts = item.get("parts") if isinstance(item.get("parts"), list) else []
        stamp = (info.get("time") or {}).get("created") or 0
        found.append({"role": role, "parts": parts,
                      "time": stamp if isinstance(stamp, (int, float)) else 0})
    return sorted(found, key=lambda m: m["time"])


def all_messages(fetch) -> list[dict]:
    """Tous les messages d'une conversation : fetch(requête) rend une page ; cursor.next suivi jusqu'au bout."""
    found, query = [], "limit=200&order=asc"
    for _ in range(MAX_PAGES):
        answer = fetch(query)
        found += messages(answer)
        after = (answer.get("cursor") or {}).get("next") if isinstance(answer, dict) else None
        if not after or not answer.get("data"):
            break
        query = "limit=200&cursor=" + quote(str(after), safe="")
    return sorted(found, key=lambda m: m["time"])


def _text(part: dict) -> str:
    kind = part.get("type")
    if kind == "text" and not part.get("synthetic"):
        return str(part.get("text") or "").strip()
    if kind == "tool":
        state = part.get("state") if isinstance(part.get("state"), dict) else {}
        title = " ".join(str(state.get("title") or "").split())[:200]
        return f"*Outil : {str(part.get('tool') or '?')[:80]}{' · ' + title if title else ''}*"
    if kind == "file":
        return f"*Fichier joint : {str(part.get('filename') or '')[:200]}*"
    return ""


def markdown(mission: str, read: list[tuple[dict, list[dict]]], when: str) -> str:
    """Conversations de la mission en Markdown, la plus ancienne d'abord : texte entier, outils en une ligne."""
    out = [f"# Conversation : {mission or 'mission'}", "", f"Exportée le {when} depuis la session.", ""]
    size = 0
    for chat, items in read:
        out += [f"## {' '.join(str(chat.get('title') or 'Conversation').split())[:200]}", ""]
        for m in items:
            parts = [t for t in (_text(p) for p in m["parts"] if isinstance(p, dict)) if t]
            if not parts:
                continue
            block = f"**{'Utilisateur' if m['role'] == 'user' else 'Agent'}** · {_stamp(m['time'])}\n\n" + "\n\n".join(parts)
            size += len(block)
            if size > MAX_EXPORT:
                return "\n".join([*out, "*Export arrêté ici : conversation trop longue.*", ""])
            out += [block, "", "---", ""]
    return "\n".join(out)


def _part(part: dict) -> str:
    kind = part.get("type")
    if kind == "text" and not part.get("synthetic"):
        text = str(part.get("text") or "")
        return f'<div class="text">{html.escape(text[:MAX_TEXT])}{"…" if len(text) > MAX_TEXT else ""}</div>' if text.strip() else ""
    if kind == "tool":
        state = part.get("state") if isinstance(part.get("state"), dict) else {}
        title = state.get("title") or ""
        return (f'<div class="tool">Outil : {html.escape(str(part.get("tool") or "?")[:80])}'
                f'{" · " + html.escape(str(title)[:200]) if title else ""}</div>')
    if kind == "file":
        return f'<div class="tool">Fichier joint : {html.escape(str(part.get("filename") or "")[:200])}</div>'
    return ""


def _stamp(value: float) -> str:
    seconds = value / 1000 if value > 1e11 else value  # OpenCode compte en millisecondes
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(seconds)) if seconds else ""


def page(mission: str, owner: str, listed: list[dict], current: str, read: list[dict]) -> str:
    """Page de lecture : onglets des conversations, messages de la conversation choisie, lien vers les fichiers."""
    tabs = "".join(f'<a href="?c={html.escape(c["id"])}"{" aria-current=page" if c["id"] == current else ""}>'
                   f'{html.escape(str(c.get("title") or "Conversation")[:60])}</a>' for c in listed[:20])
    body = []
    for m in read:
        parts = "".join(_part(p) for p in m["parts"] if isinstance(p, dict))
        if parts:
            who = "Utilisateur" if m["role"] == "user" else "Agent"
            body.append(f'<article class="msg {m["role"]}"><div class="who">{who} · {_stamp(m["time"])}</div>{parts}</article>')
    content = "".join(body) or '<p class="muted">Aucun message dans cette conversation pour l’instant.</p>'
    if not listed:
        content = '<p class="muted">Aucune conversation dans cette session pour l’instant.</p>'
    title = html.escape(mission or "Mission")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="{REFRESH}"><title>{title} · lecture</title><style>{CSS}</style></head><body>
<header><h1>{title}</h1><span class="tag">Lecture seule{" · session de " + html.escape(owner) if owner else ""}</span>
<a href="/_myskills/fichiers">Fichiers de la mission</a></header>
<main><nav aria-label="Conversations">{tabs}</nav>{content}
<p class="muted">Page rechargée toutes les {REFRESH} secondes. Vous suivez le travail sans pouvoir écrire à l’agent.</p></main></body></html>"""
