"""Page d'administration du hub : occupation, sessions, coûts et mise en pause (hub.admins).

L'administrateur voit qui utilise quelle session et combien elle coûte, jamais le contenu d'une mission : ni
conversation, ni fichiers, ni entrée dans la session d'un autre. Bibliothèque standard seulement.
"""

import html
import time

import budget
import hub_pages


def allowed(hub: dict, user: str) -> bool:
    return user.lower() in {name.lower() for name in hub.get("admins") or []}


def problems(hub: dict) -> list[str]:
    names = [name.lower() for name in hub.get("admins") or []]
    return [f"hub/admins : « {name} » cité deux fois" for name in sorted({n for n in names if names.count(n) > 1})]


def summary(records: list[dict], costs: dict[str, dict], free: int | None) -> str:
    awake = sum(1 for r in records if r.get("awake", True))
    tiles = [("Sessions actives", str(awake)), ("Sessions en pause", str(len(records) - awake)),
             ("Utilisateurs", str(len({r["owner"] for r in records})))]
    if free is not None:
        tiles.append(("Places libres", str(free)))
    if costs:
        tiles.append(("Coût des sessions", budget.dollars(sum(c["spend"] for c in costs.values()))))
    return '<div class="figures">' + "".join(f'<div class="card"><div class="muted small">{label}</div><b>{value}</b></div>'
                                             for label, value in tiles) + "</div>"


def row(r: dict, cost: dict | None, running: str, blocked: bool, token: str, can_sleep: bool, days: float) -> str:
    awake = r.get("awake", True)
    state = running or ("Accès retiré" if blocked else "Active" if awake else "En pause")
    left = days - (time.time() - (r.get("last_used") or r["created"])) / 86400
    title = "Mission éphémère" if r.get("ephemeral") else r["mission"]
    spent = f'<td class="cost">{budget.dollars(cost["spend"]) if cost else "–"}</td>' if cost is not None else ""
    stop = (f'<form method="post" action="/administration/pause">{token}<input type="hidden" name="session" value="{r["id"]}">'
            '<button class="btn small">Mettre en pause</button></form>' if awake and can_sleep and not running else "")
    return (f'<tr><td>{html.escape(title)}<div class="muted small">{html.escape(r["owner"])}</div></td><td>{html.escape(state)}</td>'
            f'<td>{hub_pages.ago(r.get("last_used") or r["created"])}</td><td>{f"dans {max(0, left):.0f} j"}</td>{spent}<td>{stop}</td></tr>')


def page(records: list[dict], costs: dict[str, dict], free: int | None, token: str, can_sleep: bool, running: dict[str, str],
         blocked: set[str], days) -> str:
    """Page entière ; costs vide : pas de budget LiteLLM, colonne absente. running : action en cours par session."""
    records = sorted(records, key=lambda r: (not r.get("awake", True), -(r.get("last_used") or r["created"])))
    rows = "".join(row(r, costs.get(r["id"], {}) if costs else None, running.get(r["id"], ""), r["id"] in blocked, token, can_sleep, days(r))
                   for r in records)
    head = '<th class="cost">Coût</th>' if costs else ""
    table = (f'<div class="card scroll"><table class="grid"><thead><tr><th>Mission et propriétaire</th><th>État</th><th>Dernier usage</th>'
             f'<th>Suppression</th>{head}<th><span class="sr">Action</span></th></tr></thead><tbody>{rows}</tbody></table></div>'
             if rows else '<p class="muted">Aucune session.</p>')
    return f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Administration</h1><p class="muted">Occupation du service. Le contenu des missions n’est pas visible ici. Une session mise en pause
garde son espace, et son propriétaire la reprend quand il veut ; une réponse de l’agent en cours est interrompue.</p></div>
{summary(records, costs, free)}{table}</main>"""
