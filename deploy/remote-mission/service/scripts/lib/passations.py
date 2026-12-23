"""Passer la main : la mission d'une session reprise par un collègue, depuis le travail publié de son propriétaire.

Le propriétaire désigne un collègue qui a le droit d'ouvrir une session sur la mission. Le hub publie son travail, met
sa session en pause et note la passation : mission, personnes et branche GitLab, rien du contenu. Quand le collègue
accepte, sa propre session part de cette branche et l'agent lui résume la mission. La passation disparaît une fois
l'espace copié, annulée, ou après MAX_DAYS. Bibliothèque standard seulement.
"""

import html
import json
import os
import threading
import time
from pathlib import Path

import hub_pages
import relecteurs

MAX_DAYS = 21
FIELDS = ("mission", "owner", "name", "to", "branch")


class Store:
    def __init__(self, path: Path):
        self.path, self.lock = path, threading.Lock()

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [p for p in data if isinstance(p, dict) and all(isinstance(p.get(k), str) for k in FIELDS)
                and time.time() - (p.get("time") or 0) < MAX_DAYS * 86400] if isinstance(data, list) else []

    def _write(self, items: list[dict]) -> None:
        temp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.path)
        except OSError as error:
            raise relecteurs.StoreError(f"passation non enregistrée ({type(error).__name__})") from None

    def given(self, mission: str, owner: str) -> dict | None:
        """Passation proposée par owner sur mission."""
        with self.lock:
            return next((p for p in self._read() if p["mission"] == mission and p["owner"] == owner), None)

    def received(self, user: str) -> list[dict]:
        with self.lock:
            return [p for p in self._read() if p["to"] == user.lower()]

    def accepted(self, mission: str, user: str) -> dict | None:
        return next((p for p in self.received(user) if p["mission"] == mission and p.get("accepted")), None)

    def give(self, mission: str, owner: str, name: str, to: str, branch: str) -> None:
        """Une passation par mission et par personne qui passe la main ; la nouvelle remplace l'ancienne."""
        with self.lock:
            kept = [p for p in self._read() if (p["mission"], p["owner"]) != (mission, owner)]
            self._write([*kept, {"mission": mission, "owner": owner, "name": name[:100], "to": to.lower(), "branch": branch,
                                 "time": int(time.time())}])

    def accept(self, mission: str, owner: str, user: str) -> bool:
        with self.lock:
            items, found = self._read(), False
            for p in items:
                if p["mission"] == mission and p["to"] == user.lower():
                    p["accepted"] = p["owner"] == owner  # une seule à la fois par mission
                    found = found or p["accepted"]
            self._write(items)
            return found

    def drop(self, mission: str, owner: str = "", to: str = "") -> None:
        """Passation annulée par owner, ou refusée ou terminée par to."""
        with self.lock:
            items = self._read()
            kept = [p for p in items if p["mission"] != mission or (owner and p["owner"] != owner) or (to and p["to"] != to.lower())]
            if len(kept) != len(items):
                self._write(kept)


def card(p: dict, title: str, csrf: str) -> str:
    """Passation reçue, sur l'accueil du collègue."""
    fields = (f'<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="mission" value="{html.escape(p["mission"])}">'
              f'<input type="hidden" name="de" value="{html.escape(p["owner"])}">')
    return f"""<article class="card session"><div class="row"><div class="ident">{hub_pages.tile(p["mission"])}<div>
<div class="title">{html.escape(title)}</div><div class="muted small">{html.escape(p["name"] or p["owner"])} vous passe la main</div></div></div></div>
<div class="actions"><form method="post" action="/passations">{fields}<button class="btn primary">Reprendre la mission{hub_pages.icon("arrow")}</button></form>
<form method="post" action="/passations">{fields}<input type="hidden" name="refuser" value="1"><button class="btn">Refuser</button></form></div></article>"""


def page(title: str, sid: str, csrf: str, given: dict | None) -> str:
    """Page « Passer la main » du propriétaire."""
    token = f'<input type="hidden" name="csrf" value="{csrf}">'
    pending = (f'<div class="card"><p>En attente de <b>{html.escape(given["to"])}</b>.</p><form method="post" action="/sessions/{sid}/passation">'
               f'{token}<input type="hidden" name="annuler" value="1"><button class="btn">Annuler cette passation</button></form></div>'
               if given else "")
    return f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Passer la main</h1><p class="muted">{html.escape(title)}</p></div>{pending}
<form method="post" action="/sessions/{sid}/passation" class="wizard-form">{token}
<fieldset class="fields"><legend>À qui ?</legend>
<label for="nom">Nom d’utilisateur GitLab de votre collègue</label><input id="nom" name="nom" maxlength="255" required>
<span class="muted small">Il doit pouvoir modifier la mission dans GitLab et ne pas y avoir de session.</span></fieldset>
<p class="muted small">Votre travail est envoyé dans GitLab, puis votre session est mise en pause. Votre collègue repart de ce travail dans
sa propre session, et l’agent lui résume la mission. Il ne voit pas vos conversations.</p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary">Passer la main</button></div></form></main>"""
