"""Étapes du démarrage d'une session, montrées pendant l'attente (réveil ou création) : sans script.

Le hub montre la première (conteneur injoignable : image, volumes) ; la porte, une fois lancée, les suivantes
(copie ou reprise de l'espace, skills et méthode, OpenCode, conversation de démarrage). Les deux pages se
rechargent par <meta http-equiv="refresh">, jamais par un script. Bibliothèque standard seulement.
"""

import html

STEPS = (
    ("conteneur", "Démarrage du conteneur (image et volumes)"),
    ("copie", "Copie de la mission depuis GitLab"),
    ("outils", "Installation des skills et de la méthode"),
    ("opencode", "Démarrage d'OpenCode"),
    ("conversation", "Ouverture de la conversation"),
)
CREATED = "Préparation de la mission éphémère"
RESUMED = "Reprise de l'espace de la session"
USUAL = "Comptez 35 à 60 secondes après une mise en veille, un peu plus à la création."

CSS = (".boot{list-style:none;margin:16px 0;padding:0;display:grid;gap:8px}"
       ".boot li{display:flex;align-items:center;gap:10px;font-size:14px}"
       ".boot li::before{content:'';flex:none;width:12px;height:12px;border-radius:50%;border:2px solid #9aa3ad}"
       ".boot li.done{color:#5b6570}.boot li.done::before{background:#2f9e6a;border-color:#2f9e6a}"
       ".boot li.now{font-weight:600}.boot li.now::before{border-color:#3b6fd8;background:#cfe0ff}"
       ".boot li.todo{color:#9aa3ad}")


def steps(stage: str, resumed: bool = False, ephemeral: bool = False) -> str:
    """Liste des étapes : faites, en cours (stage), à venir. Étape inconnue : la première en cours."""
    ids = [s for s, _ in STEPS]
    current = ids.index(stage) if stage in ids else 0
    rows = []
    for index, (step, label) in enumerate(STEPS):
        if step == "copie" and (resumed or ephemeral):
            label = RESUMED if resumed else CREATED
        state = "done" if index < current else "now" if index == current else "todo"
        mark = {"done": "fait", "now": "en cours", "todo": "à venir"}[state]
        rows.append(f'<li class="{state}"><span>{html.escape(label)}</span>'
                    f'<span class="muted small" style="margin-left:auto">{mark}</span></li>')
    return f'<ol class="boot" aria-label="Étapes du démarrage">{"".join(rows)}</ol>'


TROUBLES = {  # Backend.trouble : ce qui bloque le démarrage, et quoi faire
    "quota": ("Toutes les places sont prises",
              "Le nombre maximal de sessions actives est atteint. La vôtre démarrera dès qu’une place se libère : mettez en "
              "pause une session que vous n’utilisez pas, ou prévenez l’administrateur des missions. Votre travail est gardé."),
    "place": ("En attente d’une machine libre",
              "Les machines sont pleines. Une de plus peut s’ajouter toute seule en quelques minutes ; au-delà de dix minutes, "
              "mettez en pause une session inutilisée ou prévenez l’administrateur des missions. Votre travail est gardé."),
    "image": ("Session impossible à démarrer pour l’instant",
              "Le programme de la session est introuvable. Attendre ne suffira sans doute pas : prévenez l’administrateur des "
              "missions. Votre travail est gardé."),
}


def trouble(code: str) -> str:
    """Encadré du blocage, vide si le démarrage suit son cours."""
    title, text = TROUBLES.get(code, ("", ""))
    return f'<p class="alert" role="alert"><b>{html.escape(title)}.</b> {html.escape(text)}</p>' if title else ""


def elapsed(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"Depuis {seconds} s" if seconds < 120 else f"Depuis {seconds // 60} min"


def gate_page(stage: str, resumed: bool, seconds: float, ephemeral: bool = False) -> bytes:
    """Page d'attente servie par la porte (espace pas encore prêt), relayée telle quelle par le hub."""
    return ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta http-equiv="refresh" content="3">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Session</title>'
            f"<style>body{{font:15px system-ui,sans-serif;margin:0;background:#f6f7f9;color:#1d2329}}"
            ".card{max-width:480px;margin:10vh auto;background:#fff;border-radius:12px;padding:24px 28px;"
            "box-shadow:0 1px 3px rgba(0,0,0,.08)}h1{font-size:20px;margin:0 0 6px}.muted{color:#5b6570}"
            f".small{{font-size:13px}}{CSS}</style></head><body><main class=\"card\"><h1>Votre session démarre</h1>"
            f'<p class="muted small">{html.escape(elapsed(seconds))}. {html.escape(USUAL)} Cette page se recharge '
            "toute seule et ouvre la mission dès qu'elle est prête.</p>"
            f"{steps(stage, resumed, ephemeral)}</main></body></html>").encode("utf-8")
