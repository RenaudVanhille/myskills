"""Sorties par domaine d'une mission (egress) : cases cochées par un mainteneur."""

import html
from urllib.parse import urlencode

import access
import creation
import discovery
import egress
from hub_pages import card, csrf_field
from pages.commun import Page, UNKNOWN_MISSION, audit

def picked(config: dict, form: dict) -> list[str]:
    """Entrées du catalogue de sorties cochées dans un formulaire (cases sortie-<id>)."""
    return [key for key in (config.get("egress") or {}).get("catalog", {}) if form.get(egress.TOPIC + key) == "1"]


class Sorties(Page):
    def exit_fields(self, chosen: list[str], bare: bool = False) -> str:
        """Cases des entrées du catalogue de sorties (formulaire de création, page des sorties) ; bare : sans le cadre
        ni sa légende (étape de l'assistant de création, qui a les siens)."""
        catalog = (self.hub.config.get("egress") or {}).get("catalog", {})
        if not catalog:
            return ""
        boxes = "".join(
            f'<label class="check"><input type="checkbox" name="sortie-{html.escape(key)}" value="1"'
            f'{" checked" if key in chosen else ""}><span><b>{html.escape(e["label"])}</b>'
            f'{" · porte seule" if e.get("scope") == "porte" else ""}<br><span class="muted small">'
            f'{html.escape(", ".join(e["domains"]))}{(" · " + html.escape(e["description"])) if e.get("description") else ""}'
            f'</span></span></label>' for key, e in catalog.items())
        intro = ('<p class="muted small">Domaines que les sessions de la mission peuvent joindre, en plus de GitLab et des '
                 f'modèles. Aucune par défaut.</p>{boxes}')
        return intro if bare else f'<fieldset class="exits"><legend>Sorties autorisées</legend>{intro}</fieldset>'

    def exits_line(self, m: dict) -> str:
        if not egress.enabled(self.hub.config):
            return ""
        catalog = self.hub.config["egress"].get("catalog", {})
        names = ", ".join(catalog[k]["label"] for k in m.get("egress") or [] if k in catalog) or "aucune"
        edit = (f' · <a href="/missions/sorties?{html.escape(urlencode({"mission": m["path"]}))}">Modifier</a>'
                if catalog and creation.enabled(self.hub.config) else "")
        return f'<div class="muted small">Sorties : {html.escape(names)}{edit}</div>'

    def exits_page(self, login_id: str, login: dict, mission: str, problem: str = "", code: int = 200,
                   chosen: list[str] | None = None) -> None:
        if not (egress.enabled(self.hub.config) and creation.enabled(self.hub.config)):
            return self.send(404, "inconnu\n".encode())
        mission = mission.strip().strip("/")
        if not self.hub.reachable(mission):
            return self.fail(*UNKNOWN_MISSION)
        try:
            if access.level(self.hub.config, mission, login["user"]) < creation.MAINTAINER:
                return self.fail("Sorties", "Choisir les sorties d’une mission demande le rôle Maintainer sur son projet GitLab.", 403)
        except (PermissionError, OSError, ValueError) as error:
            return self.fail("Sorties", f"Droits illisibles : {error}", 403)
        if chosen is None:
            discovery.refresh(self.hub.config, mission)
            chosen = egress.choices(self.hub.config, self.hub.config["missions"].get(mission, {}))
        csrf = self.csrf(login_id)
        alert = f'<p class="alert">{html.escape(problem)}</p>' if problem else ""
        self.html("Sorties", card(f"Sorties de {mission}", f"""{alert}<form class="fields" method="post" action="/missions/sorties" id="sorties">
{csrf_field(csrf)}<input type="hidden" name="mission" value="{html.escape(mission)}">
{self.exit_fields(chosen)}</form><p class="muted small">Chaque domaine ouvert peut faire sortir des extraits de la mission :
n’ouvrez que ce dont elle a besoin. Le changement vaut à la prochaine entrée dans chaque session, qui redémarre.</p>""",
            '<a class="btn" href="/">Annuler</a><button class="btn primary" form="sorties">Enregistrer</button>'), code)

    def save_exits(self, login_id: str, login: dict, form: dict) -> None:
        if not (egress.enabled(self.hub.config) and creation.enabled(self.hub.config)):
            return self.send(404, "inconnu\n".encode())
        mission, exits = form.get("mission", "").strip().strip("/"), picked(self.hub.config, form)
        if not self.hub.reachable(mission):
            return self.fail(*UNKNOWN_MISSION)
        try:
            saved = creation.set_exits(self.hub.config, mission, login["user"], exits)
        except (creation.CreationError, OSError, ValueError) as error:
            audit("sorties_refusees", user=login["user"], mission=mission, erreur=str(error)[:200])
            return self.exits_page(login_id, login, mission, f"Sorties non enregistrées : {error}", 400, exits)
        audit("sorties_choisies", user=login["user"], mission=mission, sorties=saved,
              domaines=egress.domains(self.hub.config, saved))
        self.hub.forget_missions()  # choix de sorties affiché sur la ligne de la mission, pour tous
        self.redirect("/")
