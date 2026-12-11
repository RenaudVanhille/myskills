"""Pages HTML du hub (hub_server.py) : feuille de style, icônes, gabarit de page et fragments de cartes.

Scripts servis par le hub seulement (CSP script-src 'self', ASSETS) : htmx pour les actions lourdes suivies
en direct, Driver.js pour la visite guidée, static/hub/hub.js (notifications, boutons occupés). Aucun
script en ligne, aucun eval. Tout texte venu d'ailleurs (GitLab, fichiers de la mission, porte) est échappé
ici ou par l'appelant avec html.escape. Les routes et les contrôles d'accès restent dans hub_server.py.
Bibliothèque standard seulement.
"""

import hashlib
import html
import json
import re
import time
import zlib
from pathlib import Path

import avancement
import budget
import demarrage


STATIC = Path(__file__).resolve().parents[2] / "static"
# Nom servi -> (fichier sous static/, type) ; versions épinglées : voir static/vendor/README.md.
ASSETS = {"htmx.js": ("vendor/htmx-2.0.11.min.js", "text/javascript; charset=utf-8"),
          "driver.js": ("vendor/driver-1.14.0.js", "text/javascript; charset=utf-8"),
          "driver.css": ("vendor/driver-1.14.0.css", "text/css; charset=utf-8"),
          "hub.js": ("hub/hub.js", "text/javascript; charset=utf-8")}
HTMX_CONFIG = {"allowEval": False, "allowScriptTags": False, "selfRequestsOnly": True, "historyCacheSize": 0,
               "includeIndicatorStyles": False, "defaultSettleDelay": 120}
_assets: dict[str, tuple[str, bytes, str]] = {}


def asset(name: str) -> tuple[str, bytes, str] | None:
    """(adresse versionnée /_static/<empreinte>/<nom>, contenu, type) d'un fichier servi par le hub."""
    if name not in _assets and name in ASSETS:
        path, kind = ASSETS[name]
        data = (STATIC / path).read_bytes()
        _assets[name] = (f"/_static/{hashlib.sha256(data).hexdigest()[:12]}/{name}", data, kind)
    return _assets.get(name)


def when(stamp: float) -> str:
    return time.strftime("le %d/%m à %H:%M", time.localtime(stamp))


def save_state(state: dict | None, starting: bool = False) -> tuple[str, str]:
    """Ce qui manque à GitLab pour une session (dernier état vu par le hub) : classe et texte."""
    if starting and (not state or state.get("unreachable") or not state.get("ready")):
        return "muted", "La session démarre : copie de la mission dès qu’elle est prête"
    if not state or "published" not in state:
        return "muted", "Publication : état inconnu"
    if state.get("rescue"):
        return "err", f"Conflit avec GitLab : travail publié sur la branche {state.get('branch')}"
    if state.get("error"):
        return "err", f"Publication en échec : {str(state['error'])[:120]}"
    if state.get("published"):
        return "ok", "Tout est publié" + (f" ({when(state['last_publish'])})" if state.get("last_publish") else "")
    count = state.get("unpublished") or 0
    return "warn", f"{count} changement{'s' if count > 1 else ''} non publié{'s' if count > 1 else ''}"


def progress_lines(items: list[dict] | None) -> str:
    """Avancement des workflows d'une mission, une ligne chacun (texte échappé : il vient des fichiers de la mission)."""
    rows = "".join(f'<div class="progress{" wait" if i["status"] in ("en-revue", "a-reprendre") else ""}">'
                   f'{icon("flag", 14)}<span>{html.escape(avancement.line(i))}</span></div>' for i in items or [])
    return f'<div class="steps">{rows}</div>' if rows else ""


def cost_line(total: float | None) -> str:
    """Coût LLM d'une mission : somme des clés de ses sessions ouvertes (budgets LiteLLM)."""
    return (f'<div class="muted small">{icon("coin", 14)} Coût LLM des sessions ouvertes : {budget.dollars(total)}</div>'
            if total is not None else "")


def budget_line(cost: dict | None) -> str:
    """Coût et budget LLM d'une session ; budget atteint : l'agent ne peut plus appeler le modèle."""
    if not cost:
        return ""
    spent, top = cost["spend"], cost.get("max")
    if top is not None and spent >= top:
        return (f'<div class="status err">{icon("err")}<div><div>Budget LLM atteint : {budget.dollars(spent)} sur '
                f'{budget.dollars(top)}</div><div class="hint">L’agent ne peut plus appeler le modèle. Publiez votre travail '
                "et demandez à l’administrateur des missions de relever le budget.</div></div></div>")
    share = f" sur {budget.dollars(top)}" if top else ""
    return f'<div class="muted small">{icon("coin", 14)} Coût LLM : {budget.dollars(spent)}{share}</div>'


def remedy(state: dict | None, branch: str) -> str:
    """Que faire, pour l'utilisateur, d'après le dernier état de la session (vide : rien à faire)."""
    if not state or "published" not in state:
        return "Entrez dans la session pour actualiser son état."
    error = str(state.get("error") or "").lower()
    if state.get("rescue"):
        return (f"Rien n’est perdu : votre travail est sur la branche {branch}. Fusionnez-la dans GitLab (demande de "
                "fusion), ou demandez au mainteneur de la mission.")
    if state.get("unreachable"):
        return ("La session est arrêtée ou redémarre. Cliquez sur Entrer pour la relancer (une minute environ), "
                "puis sur Publier.")
    if not error:
        return ""
    if any(word in error for word in ("403", "401", "authentication failed", "access denied", "permission denied", "not allowed")):
        return ("GitLab a refusé la publication : déconnectez-vous puis reconnectez-vous, et vérifiez que vous avez "
                "toujours le rôle Developer sur le projet de la mission.")
    if "copie de la mission" in error:
        return "Le dépôt de la mission n’a pas pu être copié : entrez de nouveau dans la session pour réessayer."
    return ("Réessayez avec Publier dans quelques minutes. Si l’erreur reste, transmettez ce message à "
            "l’administrateur des missions ; votre travail reste dans la session.")


ICONS = {
    "logo": '<path d="M3 7l9-4 9 4-9 4-9-4z"/><path d="M3 12l9 4 9-4"/><path d="M3 17l9 4 9-4"/>',
    "ok": '<path d="M20 6L9 17l-5-5"/>',
    "warn": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5"/><path d="M12 16h.01"/>',
    "err": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5"/><path d="M12 16h.01"/>',
    "muted": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5"/><path d="M12 17h.01"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "arrow": '<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>',
    "upload": '<path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M5 20h14"/>',
    "more": '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
    "pause": '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
    "trash": '<path d="M4 7h16"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M6 7l1 13h10l1-13"/><path d="M9 7V4h6v3"/>',
    "branch": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10"/><path d="M18 9c0 5-6 4-11 8"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "flag": '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
    "chevron": '<path d="M6 9l6 6 6-6"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "coin": '<circle cx="12" cy="12" r="9"/><path d="M14.5 9a2.5 2 0 0 0-5 0c0 3 5 2 5 5a2.5 2 0 0 1-5 0"/><path d="M12 6v2"/><path d="M12 16v2"/>',
    "merge": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/><path d="M6 7v10"/><path d="M6 7c0 6 6 6 12 10"/>',
}


def readers_pop(names: list[str], sid: str, token: str) -> str:
    """Relecteurs de la session : liste, retrait et invitation (utilisateur GitLab qui voit la mission)."""
    rows = "".join(f'<li><span>{html.escape(n)}</span><form method="post" action="/sessions/{sid}/relecteurs">{token}'
                   f'<input type="hidden" name="nom" value="{html.escape(n)}"><input type="hidden" name="retirer" value="1">'
                   f'<button class="btn small">Retirer</button></form></li>' for n in names)
    listing = f'<ul class="readers">{rows}</ul>' if rows else '<p class="muted small">Aucun relecteur invité.</p>'
    count = f' <span class="count">{len(names)}</span>' if names else ""
    return f"""<details class="pop" data-tour="relecteurs"><summary class="btn">{icon("eye")}Relecteurs{count}{icon("chevron", 14)}</summary>
<div class="panel">{listing}<form method="post" action="/sessions/{sid}/relecteurs">{token}
<label for="r-{sid}">Inviter un relecteur</label>
<input id="r-{sid}" name="nom" maxlength="255" required placeholder="Nom d’utilisateur GitLab">
<span class="muted small">Il suit la conversation et les fichiers en lecture seule, sans écrire à l’agent ; il doit pouvoir voir la mission dans GitLab.</span>
<button class="btn primary">Inviter</button></form></div></details>"""


def icon(name: str, size: int = 16) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def ago(stamp: float) -> str:
    """Il y a combien de temps, en clair (au-delà d'une semaine : la date)."""
    delta = max(0, time.time() - stamp)
    if delta < 60:
        return "à l’instant"
    if delta < 3600:
        return f"il y a {int(delta // 60)} min"
    if delta < 86400:
        return f"il y a {int(delta // 3600)} h"
    if delta < 7 * 86400:
        days = int(delta // 86400)
        return "hier" if days == 1 else f"il y a {days} jours"
    return when(stamp)


def tile(name: str) -> str:
    """Pastille de couleur stable (d'après le nom) avec les initiales d'une mission."""
    hue = zlib.crc32(name.encode("utf-8")) % 8
    words = [w for w in re.split(r"[^\w]+", name.split("/")[-1]) if w]
    letters = ((words[0][0] + words[1][0]) if len(words) > 1 else name.split("/")[-1][:2]).upper()
    return f'<span class="tile h{hue}" aria-hidden="true">{html.escape(letters)}</span>'


def initials(user: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", user) if p]
    return ((parts[0][0] + parts[1][0]) if len(parts) > 1 else user[:2]).upper()


STYLE = """:root{--bg:#F4F5F9;--card:#fff;--text:#111827;--muted:#5F6676;--line:#E6E8EF;--field:#D5D9E2;
--accent:#4F46E5;--accent2:#7C3AED;--on-accent:#fff;--accent-soft:#EEF0FE;--ok:#15803D;--ok-bg:#E9F8EF;--warn:#A1520A;
--warn-bg:#FFF5E6;--danger:#B42318;--danger-bg:#FDECEA;--chip:#EFF1F5;--chip-ink:#475067;
--shadow:0 1px 2px rgba(16,24,40,.05),0 8px 24px -12px rgba(16,24,40,.12);--pop:0 12px 32px -8px rgba(16,24,40,.25)}
@media (prefers-color-scheme:dark){:root{--bg:#0E1016;--card:#171A22;--text:#ECEEF3;--muted:#A0A7B6;--line:#262A35;
--field:#363B48;--accent:#8B93FF;--accent2:#B28CFF;--on-accent:#0D0F1A;--accent-soft:#20233A;--ok:#6EE7A0;--ok-bg:#12291C;
--warn:#F5B76B;--warn-bg:#2E2111;--danger:#F7877C;--danger-bg:#331614;--chip:#222632;--chip-ink:#C5CAD6;
--shadow:0 1px 2px rgba(0,0,0,.4);--pop:0 12px 32px -8px rgba(0,0,0,.6)}}
*{box-sizing:border-box}html{background:var(--bg)}
body{margin:0;min-height:100vh;color:var(--text);font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
background:radial-gradient(1200px 400px at 10% -10%,var(--accent-soft),transparent 70%),var(--bg);-webkit-font-smoothing:antialiased}
a{color:var(--accent)}h1,h2{margin:0;line-height:1.25;letter-spacing:-.01em}h1{font-size:28px}h2{font-size:18px}p{margin:0}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}
.top{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--card) 80%,transparent);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.top .wrap{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;padding-top:10px;padding-bottom:10px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:16px;color:var(--text);text-decoration:none}
.logo{width:32px;height:32px;border-radius:10px;background:linear-gradient(135deg,var(--accent),var(--accent2));color:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 12px -4px var(--accent)}
.me{display:flex;align-items:center;gap:10px}.me .name{font-weight:600;font-size:14px;line-height:1.2}
.avatar{width:32px;height:32px;border-radius:50%;background:linear-gradient(135deg,var(--accent-soft),var(--chip));color:var(--accent);font-weight:700;font-size:12px;display:inline-flex;align-items:center;justify-content:center;flex:none}
.avatar.small{width:24px;height:24px;font-size:10px;border:2px solid var(--card);margin-left:-6px}.avatar.small:first-child{margin-left:0}
main.wrap{padding-top:36px;padding-bottom:56px;display:flex;flex-direction:column;gap:40px}
section{display:flex;flex-direction:column;gap:16px}
.hello{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:16px}
.hello p{margin-top:6px}
.head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px}
.head h2{display:flex;align-items:center;gap:8px}.count{font-size:12px;font-weight:600;padding:1px 8px;border-radius:999px;background:var(--chip);color:var(--chip-ink)}
.muted{color:var(--muted)}.small{font-size:13px}.ok{color:var(--ok)}.warn{color:var(--warn)}.err{color:var(--danger)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;display:flex;flex-direction:column;gap:16px;box-shadow:var(--shadow)}
.session{transition:border-color .15s,box-shadow .15s}.session:hover{border-color:color-mix(in srgb,var(--accent) 35%,var(--line))}
.row{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}.ident{display:flex;gap:12px;min-width:0}
.ident>div{min-width:0}.title{font-weight:600;font-size:16px;overflow-wrap:anywhere}
.tile{width:40px;height:40px;border-radius:12px;flex:none;display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;color:#fff}
.h0{background:linear-gradient(135deg,#6366F1,#8B5CF6)}.h1{background:linear-gradient(135deg,#0EA5E9,#6366F1)}.h2{background:linear-gradient(135deg,#10B981,#0EA5E9)}
.h3{background:linear-gradient(135deg,#F59E0B,#EF4444)}.h4{background:linear-gradient(135deg,#EC4899,#8B5CF6)}.h5{background:linear-gradient(135deg,#14B8A6,#22C55E)}
.h6{background:linear-gradient(135deg,#F97316,#EC4899)}.h7{background:linear-gradient(135deg,#64748B,#334155)}
.status{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:12px;font-size:14px;background:var(--chip);color:var(--chip-ink)}
.status svg{flex:none;margin-top:3px}.status.ok{background:var(--ok-bg);color:var(--ok)}.status.warn{background:var(--warn-bg);color:var(--warn)}
.status.err{background:var(--danger-bg);color:var(--danger)}.status .hint{color:var(--text);opacity:.8;font-size:13px;margin-top:2px}
.meta{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;color:var(--muted)}.meta span,.meta a{display:inline-flex;align-items:center;gap:6px}
.expire{font-size:13px;color:var(--warn);display:flex;gap:6px;align-items:center}
.steps{display:flex;flex-direction:column;gap:2px;margin-top:6px}.progress{font-size:13px;color:var(--muted);display:flex;gap:6px;align-items:flex-start}
.progress svg{flex:none;margin-top:2px}.progress.wait{color:var(--warn)}
.badge{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap;background:var(--chip);color:var(--chip-ink)}
.badge::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.badge.on{background:var(--ok-bg);color:var(--ok)}.badge.on::before{box-shadow:0 0 0 3px color-mix(in srgb,var(--ok) 25%,transparent)}
.readers{list-style:none;margin:0 0 8px;padding:0}.readers li{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:4px 0}
.tag{padding:2px 8px;border-radius:999px;background:var(--chip);color:var(--chip-ink);font-size:12px;font-weight:500}
.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}form{display:inline;margin:0}
.session .actions{margin-top:auto;padding-top:16px;border-top:1px solid var(--line)}.session .actions .primary{flex:1;justify-content:center}
.btn{min-height:40px;padding:0 16px;border:1px solid var(--field);border-radius:10px;background:var(--card);color:var(--text);font:inherit;font-weight:500;cursor:pointer;display:inline-flex;align-items:center;gap:8px;text-decoration:none;transition:background .15s,border-color .15s,transform .05s}
.btn:hover{background:var(--chip)}.btn:active{transform:translateY(1px)}
.btn.primary{background:linear-gradient(135deg,var(--accent),var(--accent2));border-color:transparent;color:var(--on-accent);font-weight:600;box-shadow:0 6px 16px -8px var(--accent)}
.btn.primary:hover{filter:brightness(1.07)}
.btn.outline{border-color:color-mix(in srgb,var(--accent) 45%,var(--field));color:var(--accent);font-weight:600}.btn.outline:hover{background:var(--accent-soft)}
.btn.ghost{border-color:transparent;background:transparent;color:var(--danger)}.btn.danger{border-color:var(--danger);color:var(--danger)}
.btn.icon{width:40px;padding:0;justify-content:center}
details.pop{position:relative}details.pop>summary{list-style:none}details.pop>summary::-webkit-details-marker{display:none}
details.pop[open]>summary{background:var(--chip)}
.panel{position:absolute;right:0;top:calc(100% + 8px);z-index:4;width:min(320px,calc(100vw - 32px));background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--pop);padding:14px;display:flex;flex-direction:column;gap:10px}
.panel label{font-weight:600;font-size:13px}.panel input{width:100%;min-height:40px;padding:0 12px;border:1px solid var(--field);border-radius:10px;background:var(--card);color:var(--text);font:inherit}
.panel form{display:flex;flex-direction:column;gap:10px}.panel .btn{justify-content:center}
.menu{padding:6px;gap:2px;width:min(260px,calc(100vw - 32px))}.menu form{display:block}
.menu button{width:100%;min-height:40px;border:0;background:none;border-radius:8px;padding:6px 10px;font:inherit;color:var(--text);cursor:pointer;display:flex;gap:10px;align-items:flex-start;text-align:left}
.menu button:hover{background:var(--chip)}.menu button svg{margin-top:3px;flex:none}.menu button small{display:block;color:var(--muted);font-size:12px}
.menu button.danger-item{color:var(--danger)}
.fields{display:flex;flex-direction:column;gap:6px}.fields label{font-weight:600;font-size:14px;margin-top:8px}
.fields input,.fields select,.fields textarea{width:100%;min-height:42px;padding:8px 12px;border:1px solid var(--field);border-radius:10px;background:var(--card);color:var(--text);font:inherit}
.exits{border:1px solid var(--field);border-radius:10px;padding:8px 12px 12px;margin:12px 0 0}.exits legend{font-weight:600;font-size:14px;padding:0 4px}
.fields .check{display:flex;gap:10px;align-items:flex-start;font-weight:400}.fields .check input{width:auto;min-height:0;margin-top:4px}
.btn:focus-visible,.chip:focus-visible,summary:focus-visible,.menu button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tools{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
.search{flex:1 1 280px;min-width:0;max-width:100%;display:flex;gap:8px;align-items:center;position:relative}.search svg{position:absolute;left:14px;color:var(--muted)}
.search input{flex:1;min-width:0;height:44px;padding:0 14px 0 42px;border:1px solid var(--field);border-radius:12px;background:var(--card);color:var(--text);font:inherit;box-shadow:var(--shadow)}
.chips{display:flex;gap:4px;max-width:100%;overflow-x:auto;scrollbar-width:none;padding:4px;border-radius:12px;background:var(--chip)}
.chip{min-height:36px;padding:0 14px;white-space:nowrap;flex:none;border-radius:9px;display:inline-flex;align-items:center;color:var(--chip-ink);text-decoration:none;font-size:14px;font-weight:500}
.chip:hover{color:var(--text)}.chip[aria-current]{background:var(--card);color:var(--text);box-shadow:var(--shadow)}
.list{background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:hidden;box-shadow:var(--shadow)}
.item{display:flex;flex-wrap:wrap;align-items:center;gap:16px;padding:16px 20px;border-top:1px solid var(--line);transition:background .15s}
.item:first-child{border-top:0}.item:hover{background:color-mix(in srgb,var(--chip) 50%,transparent)}
.item .text{flex:999 1 360px;min-width:0;display:flex;gap:14px}.item .body{min-width:0;display:flex;flex-direction:column;gap:2px}
.item .line{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.item .go{flex:1 0 auto;display:flex;justify-content:flex-end;text-align:right;max-width:100%}.item .go .small{max-width:260px}
.who{display:flex;align-items:center;gap:8px;margin-top:6px}.faces{display:inline-flex}.empty{padding:40px 20px;text-align:center}
.alert{border-radius:12px;padding:12px 14px;background:var(--warn-bg);color:var(--warn)}
.center{max-width:560px;margin:64px auto;padding:0 16px}.center .card{padding:28px;gap:16px}
.bar{height:6px;border-radius:999px;background:var(--chip);overflow:hidden}.bar span{display:block;width:40%;height:100%;background:linear-gradient(90deg,var(--accent),var(--accent2))}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (max-width:560px){h1{font-size:24px}.me .who-text{display:none}}
@keyframes spin{to{transform:rotate(360deg)}}@keyframes shimmer{to{background-position:-200% 0}}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(250%)}}@keyframes fade{from{opacity:.35;transform:translateY(2px)}}
.spinner{flex:none;width:16px;height:16px;margin-top:2px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:spin .8s linear infinite}
button.busy,form.htmx-request button{cursor:progress;opacity:.85}
button.busy::after,form.htmx-request button::after{content:"";width:14px;height:14px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:spin .8s linear infinite;flex:none}
.session{position:relative;overflow:visible}.session.busy{border-color:color-mix(in srgb,var(--accent) 55%,var(--line))}
.session.busy::before{content:"";position:absolute;left:16px;right:16px;top:-1px;height:3px;border-radius:3px;overflow:hidden;background:linear-gradient(90deg,transparent,var(--accent),var(--accent2),transparent);background-size:40% 100%;background-repeat:no-repeat;animation:slide 1.4s ease-in-out infinite}
.status.run{background:var(--accent-soft);color:var(--accent)}.status.run .hint{color:var(--text)}
.htmx-added{animation:fade .3s ease-out}
.confirm{display:flex;flex-direction:column;gap:10px;padding:12px 14px;border-radius:12px;background:var(--danger-bg);color:var(--danger)}
.confirm .actions{gap:6px}.confirm p{color:var(--text)}
.skeleton{display:flex;flex-direction:column;gap:6px;margin-top:6px}.sk{display:block;height:12px;width:min(260px,70%);border-radius:6px;background:linear-gradient(90deg,var(--chip) 25%,var(--line) 50%,var(--chip) 75%);background-size:200% 100%;animation:shimmer 1.4s linear infinite}
.toasts{position:fixed;right:16px;bottom:16px;z-index:50;display:flex;flex-direction:column;gap:8px;max-width:min(420px,calc(100vw - 32px))}
.toast{display:flex;align-items:flex-start;gap:12px;padding:12px 14px 12px 16px;border-radius:12px;background:var(--card);color:var(--text);border:1px solid var(--line);border-left:4px solid var(--ok);box-shadow:var(--pop);font-size:14px;transform:translateY(12px);opacity:0;transition:transform .25s,opacity .25s}
.toast.in{transform:none;opacity:1}.toast.warn{border-left-color:var(--warn)}.toast.err{border-left-color:var(--danger)}
.toast span{flex:1}.toast-x{border:0;background:none;color:var(--muted);font-size:18px;line-height:1;cursor:pointer;padding:0 2px}
.btn.quiet{border-color:transparent;background:transparent;color:var(--muted)}.btn.quiet:hover{background:var(--chip);color:var(--text)}
.op{max-width:560px;margin:64px auto;padding:0 16px}.op .card{padding:28px;gap:14px}.op .lead{display:flex;gap:14px;align-items:center}
.op .spinner{width:22px;height:22px;color:var(--accent)}.boot li .mark{margin-left:auto}
.driver-popover.visite{background:var(--card);color:var(--text);border:1px solid var(--line);border-radius:16px;box-shadow:var(--pop);padding:18px 20px;max-width:340px;font-family:inherit}
.driver-popover.visite .driver-popover-title{font-size:17px;font-weight:700}.driver-popover.visite .driver-popover-description{color:var(--muted);font-size:14px;line-height:1.5}
.driver-popover.visite .driver-popover-progress-text{color:var(--muted)}.driver-popover.visite .driver-popover-arrow{border-color:var(--card)}
.driver-popover.visite .driver-popover-footer button{border-radius:10px;padding:6px 12px;font:inherit;font-size:13px;text-shadow:none;border:1px solid var(--field);background:var(--card);color:var(--text)}
.driver-popover.visite .driver-popover-footer button.driver-popover-next-btn{background:linear-gradient(135deg,var(--accent),var(--accent2));border-color:transparent;color:var(--on-accent);font-weight:600}
.driver-popover.visite .driver-popover-close-btn{color:var(--muted)}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition:none!important}}""" + demarrage.CSS


def page(title: str, body: str, bar: str = "", home: str = "/", tour: dict | None = None,
         notices: list[dict] | None = None, scripts: bool = True) -> bytes:
    """Page du hub : bandeau (marque, utilisateur) et contenu ; scripts du hub seulement (CSP script-src 'self').

    tour : visite guidée (Driver.js) proposée à la première venue, avec ses réglages (jours de conservation) ;
    notices : notifications à montrer à l'arrivée ({message, kind}), résultats d'actions finies entre-temps ;
    scripts : False pour une page servie sur l'hôte d'une session (attente du réveil), où /_static n'est pas au hub."""
    names = (["htmx.js", "hub.js"] + (["driver.js"] if tour else [])) if scripts else []
    tags = "".join(f'<script src="{asset(n)[0]}" defer></script>' for n in names)
    if tour:
        tags += f'<link rel="stylesheet" href="{asset("driver.css")[0]}">'
    attrs = (f' data-tour="accueil" data-jours="{int(tour.get("days", 21))}"' if tour else "")
    avis = (f'<template id="avis" data-avis="{html.escape(json.dumps(notices, ensure_ascii=False))}"></template>'
            if notices else "")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
{f'<meta name="htmx-config" content="{html.escape(json.dumps(HTMX_CONFIG))}">' if scripts else ""}{tags}
<style>{STYLE}</style></head><body{attrs}><header class="top"><div class="wrap">
<a class="brand" href="{html.escape(home)}"><span class="logo">{icon("logo", 18)}</span>Missions</a>{bar}</div></header>
{body}<div id="toasts" class="toasts" aria-live="polite"></div>{avis}</body></html>""".encode("utf-8")


def operation_steps(steps: list[str], index: int, done: bool) -> str:
    """Étapes d'une action du hub : faites, en cours, à venir (même dessin que le démarrage d'une session)."""
    rows = []
    for i, label in enumerate(steps):
        state = "done" if done or i < index else "now" if i == index else "todo"
        mark = {"done": "fait", "now": "en cours", "todo": "à venir"}[state]
        rows.append(f'<li class="{state}"><span>{html.escape(label)}</span><span class="muted small mark">{mark}</span></li>')
    return f'<ol class="boot" aria-label="Étapes">{"".join(rows)}</ol>'


def skeleton(element_id: str, lines: int = 1) -> str:
    """Emplacement animé en attendant une donnée lente (avancement, coût), remplacé par htmx (hx-swap-oob)."""
    bars = "".join('<span class="sk"></span>' for _ in range(lines))
    return f'<div id="{element_id}" class="skeleton" aria-busy="true" aria-label="Chargement">{bars}</div>'


def card(title: str, text: str, actions: str = "") -> str:
    """Message seul au centre de la page (connexion, erreur, confirmation)."""
    return (f'<main class="center"><div class="card"><h1>{title}</h1>{text}'
            f'<div class="actions">{actions}</div></div></main>')
