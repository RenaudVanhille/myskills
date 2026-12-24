"""Accueil du hub : missions, sessions, recherche, ce qui attend l'utilisateur, avancement et coûts arrivés après la page."""

import hashlib
import html
import time
from concurrent.futures import TimeoutError as FutureTimeout
from urllib.parse import urlencode

import avancement
import creation
import passations
from hub_pages import budget_line, cost_line, csrf_field, icon, initials, progress_lines, skeleton, tile, tip
from pages.commun import BACKEND_ERRORS, Page

HOME_WAIT = 1.0  # attente de l'avancement et des coûts avant d'afficher l'accueil (le reste arrive ensuite)
WATCHED_SECONDS = 150  # onglet de session tenu pour ouvert
FILTERS = {"toutes": "Toutes", "miennes": "Avec ma session", "equipe": "Où d’autres travaillent"}


def slot(prefix: str, mission: str) -> str:
    """Identifiant HTML stable d'un emplacement de l'accueil pour une mission (avancement, coût)."""
    return f"{prefix}-{hashlib.sha256(mission.encode('utf-8')).hexdigest()[:12]}"


class Accueil(Page):
    def home_data(self, login: dict, query: dict) -> dict:
        """Missions, sessions et filtres de l'accueil (sans l'avancement ni les coûts, plus lents)."""
        search, chosen = query.get("q", "").strip()[:100], query.get("filtre", "")
        chosen = chosen if chosen in FILTERS else "toutes"
        missions, errors = self.hub.missions(login)
        try:
            sessions = self.hub.backend.all()
        except BACKEND_ERRORS as error:
            sessions, errors = [], [*errors, f"Sessions illisibles : {error}"]
        titles = {m["path"]: m["title"] for m in missions}
        mine = sorted((s for s in sessions if s["owner"] == login["user"]),
                      key=lambda s: -(s.get("last_used") or s["created"]))
        own = {s["mission"]: s for s in mine}
        titles.update({s["mission"]: s["ephemeral"]["title"] for s in mine if s.get("ephemeral")})
        others: dict[str, list[str]] = {}
        for s in sessions:
            if s["owner"] != login["user"] and s["mission"] in titles:
                others.setdefault(s["mission"], []).append(s["owner"])
        needle = search.lower()
        shown = [m for m in missions
                 if (not needle or needle in f'{m["path"]} {m["title"]} {m.get("description") or ""}'.lower())
                 and (chosen == "toutes" or (chosen == "miennes" and m["path"] in own)
                      or (chosen == "equipe" and m["path"] in others))]
        return {"search": search, "chosen": chosen, "missions": missions, "errors": errors, "sessions": sessions,
                "titles": titles, "mine": mine, "own": own, "others": others, "shown": shown,
                "costed": [s for s in sessions if s["mission"] in titles]}

    def slow_data(self, data: dict, token: str, wait: float | None) -> tuple[dict | None, dict | None]:
        """(avancement, coûts) lus en parallèle ; wait : attente maximale, None pour ce qui n'est pas arrivé à temps
        (l'accueil met alors un emplacement animé, rempli par /accueil/details)."""
        progress = self.hub.pool.submit(self.hub.progress, data["shown"], data["own"], token)
        costs = self.hub.pool.submit(self.hub.costs, data["costed"])
        end = time.monotonic() + (wait if wait is not None else 120)
        found = []
        for future in (progress, costs):
            try:
                found.append(future.result(timeout=max(0.0, end - time.monotonic())))
            except FutureTimeout:
                found.append(None)
        return found[0], found[1]

    @staticmethod
    def totals(sessions: list[dict], spent: dict) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in sessions:
            if s["id"] in spent:
                out[s["mission"]] = out.get(s["mission"], 0.0) + spent[s["id"]]["spend"]
        return out

    def todo(self, mine: list[dict], titles: dict) -> str:
        """« À faire par vous » : étapes de vos sessions qui attendent votre validation ou une reprise."""
        items = []
        for s in mine:
            for item in avancement.clean((self.hub.saves.get(s["id"]) or {}).get("progress")):
                if item["status"] not in ("en-revue", "a-reprendre"):
                    continue
                review = item["status"] == "en-revue"
                verb = "Valider" if review else "Reprendre"
                items.append(f'<div class="it">{tile(s["mission"])}<div class="t"><b>{verb} : {html.escape(item["stage"] or item["workflow"])}</b>'
                             f'<span class="muted small">{html.escape(titles.get(s["mission"]) or s["mission"])} · '
                             f'{html.escape(item["workflow"])}, étape {item["position"]} sur {item["total"]}</span></div>'
                             f'<span class="pill">{"En revue" if review else "À reprendre"}</span>'
                             f'<a class="btn primary" href="/entrer/{s["id"]}{"?page=relire" if review else ""}">{"Relire" if review else "Reprendre"}{icon("arrow")}</a></div>')
        if not items:
            return ""
        return (f'<section class="todo" aria-labelledby="afaire" data-tour="afaire"><h2 id="afaire">{icon("flag")}À faire par vous '
                f'<span class="count">{len(items)}</span>{tip("L’agent a fini une étape et attend votre avis avant de continuer. « Relire » ouvre ses livrables, à valider ou à faire corriger.")}</h2>'
                f'{"".join(items[:8])}</section>')

    def hero(self, login: dict, can_create: bool) -> str:
        """Premiers pas : aucune session ni invitation, on explique en trois temps et on propose de commencer."""
        first = html.escape(login["name"].split()[0] if login["name"].split() else login["user"])
        create = (f'<a class="btn primary" href="/missions/nouvelle">{icon("plus")}Créer ma première mission</a>'
                  if can_create else "")
        steps = [("Choisissez une mission", "Celles que GitLab vous ouvre, listées ci-dessous, ou une nouvelle en quelques questions."),
                 ("Ouvrez votre espace de travail", "Une minute de démarrage : vos documents et l’agent vous attendent."),
                 ("Discutez, validez, envoyez", "L’agent avance étape par étape ; vous relisez, validez, puis envoyez votre travail dans GitLab.")]
        rows = "".join(f'<li class="s3"><span class="num">{i}</span><div><b>{t}</b><div class="muted small">{d}</div></div></li>'
                       for i, (t, d) in enumerate(steps, 1))
        return (f'<section class="hero" aria-labelledby="bienvenue"><div class="intro"><span class="tag">Premiers pas</span>'
                f'<h1 id="bienvenue">Bienvenue, {first}</h1><p class="muted lead">Ici, chaque mission a son espace de travail en '
                'ligne. Un agent lit vos documents, rédige avec vous et prépare les livrables. Vous validez à chaque étape.</p>'
                f'<div class="actions">{create}<button class="btn" type="button" data-visite>{icon("flag")}Faire la visite guidée</button></div>'
                f'<p class="muted small">Ou choisissez une mission existante ci-dessous. Les mots du hub sont expliqués dans '
                f'<a href="/aide">l’aide</a>.</p></div><ol class="steps3">{rows}</ol></section>')

    def home(self, login_id: str, login: dict, query: dict) -> None:
        csrf = self.csrf(login_id)
        data = self.home_data(login, query)
        search, chosen, missions, errors, sessions = (data[k] for k in ("search", "chosen", "missions", "errors", "sessions"))
        titles, mine, own, others, shown = (data[k] for k in ("titles", "mine", "own", "others", "shown"))
        progress, spent = self.slow_data(data, login["token"], HOME_WAIT)
        later = progress is None or spent is None
        totals = self.totals(sessions, spent) if spent is not None else None
        cards = "".join(self.session_card(s, titles.get(s["mission"]), csrf, (spent or {}).get(s["id"]), pending=spent is None)
                        for s in mine)
        simple = self.simple()
        cards = (f'<div class="cards">{cards}</div>' if cards
                 else f'<p class="muted">Aucun{" espace de travail ouvert" if simple else "e session ouverte"}. '
                      'Ouvrez une mission ci-dessous pour commencer.</p>')
        invited = set(self.hub.readers.sessions_for(login["user"]))
        follow = "".join(self.reader_card(s, titles.get(s["mission"])) for s in sessions
                         if s["id"] in invited and s["owner"] != login["user"] and s["mission"] in titles)
        follow = (f'<section aria-labelledby="relire"><div class="head"><h2 id="relire">À relire</h2>'
                  '<p class="muted small">Sessions où vous êtes invité à suivre le travail, en lecture seule.</p></div>'
                  f'<div class="cards">{follow}</div></section>' if follow else "")
        passed = "".join(passations.card(p, titles[p["mission"]] or p["mission"], csrf) for p in self.hub.passations.received(login["user"])
                         if p["mission"] in titles)
        if passed:
            follow = ('<section aria-labelledby="passees"><div class="head"><h2 id="passees">On vous passe la main</h2></div>'
                      f'<div class="cards">{passed}</div></section>') + follow
        rows = "".join(self.mission_row(m, own.get(m["path"]), sorted(others.get(m["path"], [])), csrf,
                                        (progress or {}).get(m["path"]), (totals or {}).get(m["path"]),
                                        pending=(progress is None, totals is None)) for m in shown)
        if not rows:
            rows = ('<div class="empty muted">Aucune mission ne correspond à votre recherche.</div>' if missions
                    else '<div class="empty muted">Aucune mission ne vous est ouverte dans GitLab.</div>')
        details = ""
        if later:  # avancement ou coûts trop lents : la page s'affiche, htmx les remplit dès qu'ils arrivent
            filters = urlencode({k: v for k, v in (("q", search), ("filtre", chosen)) if v})
            details = (f'<div hx-get="/accueil/details{"?" + html.escape(filters) if filters else ""}" hx-trigger="load" '
                       'hx-swap="none" aria-hidden="true"></div>')
        chips = "".join(
            f'<a class="chip" href="/?{html.escape(urlencode({"filtre": key, "q": search} if search else {"filtre": key}))}"'
            + (' aria-current="page"' if key == chosen else "") + f'>{label}</a>' for key, label in FILTERS.items())
        problems = "".join(f'<p class="alert">{html.escape(e)}</p>' for e in errors)
        days = self.hub.hub.get("retention_days", 21)
        new = ""
        can_create = creation.enabled(self.hub.config) and bool(creation.groups_for(self.hub.config, login["user"]))
        if can_create:
            new = f'<a class="btn primary" href="/missions/nouvelle" data-tour="nouvelle">{icon("plus")}Nouvelle mission</a>'
        welcome = self.hero(login, can_create) if not mine and not follow else ""
        hello = "" if welcome else f"""<div class="hello"><div><h1>Bonjour {html.escape(login["name"].split()[0] if login["name"].split() else login["user"])}</h1>
<p class="muted">{len(mine)} session{"s" if len(mine) > 1 else ""} ouverte{"s" if len(mine) > 1 else ""} · {len(missions)} mission{"s" if len(missions) > 1 else ""} accessible{"s" if len(missions) > 1 else ""}</p></div>{new}</div>"""
        temporary = (f" Mission éphémère : {creation.ephemeral_days(self.hub.config):g} jours."
                     if any(s.get("ephemeral") for s in mine) else "")
        resume = "" if welcome else f"""<section aria-labelledby="reprendre"><div class="head"><h2 id="reprendre">{"Mes espaces de travail" if simple else "Reprendre"}</h2>
<p class="muted small">{f"Votre espace est supprimé après {days} jours sans visite : envoyez votre travail avant." if simple else f"Une session inutilisée pendant {days} jours est supprimée : publiez votre travail avant."}{temporary}</p></div>
{cards}</section>"""
        self.html("Missions", f"""<main class="wrap">{problems}{welcome}{hello}{self.todo(mine, titles)}{resume}{follow}
<section aria-labelledby="toutes"><div class="head"><h2 id="toutes">Toutes vos missions <span class="count">{len(shown)}</span></h2></div>
<div class="tools" data-tour="recherche"><form class="search" method="get" action="/" role="search">{icon("search", 18)}
<label class="sr" for="q">Rechercher une mission</label>
<input id="q" type="search" name="q" value="{html.escape(search)}" placeholder="Rechercher par nom, groupe ou description">
<input type="hidden" name="filtre" value="{chosen}"><button class="btn">Rechercher</button></form>
<nav class="chips" aria-label="Filtrer les missions">{chips}</nav></div>
<div class="list">{rows}</div>
<p class="muted small">Seules les missions que GitLab vous ouvre apparaissent ici. Ouvrir une session demande le rôle Developer sur le projet.</p>
</section>{details}</main>""", bar=self.bar(login_id, login, home=True), tour={"days": days},
                  notices=self.notices(login["user"]), more=("alertes.js",))

    def activity(self, login: dict) -> None:
        """Sessions actives de l'utilisateur et travail en cours de leur agent (alertes.js). Ne compte pas comme un usage :
        une page du hub ouverte n'empêche ni la mise en veille, ni la suppression."""
        try:
            mine = [s for s in self.hub.backend.all() if s["owner"] == login["user"] and s.get("awake", True)]
        except BACKEND_ERRORS:
            mine = []
        found = []
        for record in mine:
            now = self.hub.activity(record)
            found.append({"id": record["id"], "title": self.title_of(record, login) or record["mission"], **now,
                          "watched": time.time() - self.hub.watched.get(record["id"], 0) < WATCHED_SECONDS})
        self.json(200, {"sessions": found})

    def home_details(self, login_id: str, login: dict, query: dict) -> None:
        """Avancement et coûts de l'accueil, arrivés après la page : remplacent leurs emplacements (hx-swap-oob)."""
        data = self.home_data(login, query)
        progress, spent = self.slow_data(data, login["token"], None)
        totals = self.totals(data["sessions"], spent or {})
        parts = [f'<div id="{slot("av", m["path"])}" hx-swap-oob="true">{progress_lines((progress or {}).get(m["path"]))}</div>'
                 f'<div id="{slot("cm", m["path"])}" hx-swap-oob="true">{cost_line(totals.get(m["path"]))}</div>'
                 for m in data["shown"]]
        parts += [f'<div id="cs-{s["id"]}" hx-swap-oob="true">{budget_line((spent or {}).get(s["id"]))}</div>' for s in data["mine"]]
        self.fragment("".join(parts))

    def mission_row(self, m: dict, session: dict | None, others: list[str], csrf: str, progress: list[dict] | None = None,
                    cost: float | None = None, pending: tuple[bool, bool] = (False, False)) -> str:
        path = html.escape(m["path"])
        read_only = m.get("write") is False and not session
        if m.get("local") and not session:  # menée sur le poste : le projet GitLab, pas de session
            action = (f'<a class="btn outline" href="{html.escape(self.hub.gitlab)}/{path}" target="_blank" rel="noopener noreferrer">'
                      f'Ouvrir dans GitLab{icon("arrow")}</a>')
        elif session:
            action = f'<a class="btn primary" href="/entrer/{session["id"]}">{"Continuer" if self.simple() else "Reprendre"}{icon("arrow")}</a>'
        elif read_only:
            action = '<span class="muted small">Rôle Developer requis dans GitLab pour ouvrir une session</span>'
        else:
            action = (f'<form method="post" action="/sessions">{csrf_field(csrf)}'
                      f'<input type="hidden" name="mission" value="{path}"><button class="btn outline" data-tour="ouvrir">Ouvrir</button></form>')
        who = ""
        if others:
            faces = "".join(f'<span class="avatar small" title="{html.escape(o)}">{html.escape(initials(o))}</span>' for o in others[:4])
            label = ("Session ouverte par " if len(others) == 1 else "Sessions ouvertes par ") + ", ".join(others)
            who = f'<div class="who muted small"><span class="faces">{faces}</span><span>{html.escape(label)}</span></div>'
        steps = skeleton(slot("av", m["path"])) if pending[0] else f'<div id="{slot("av", m["path"])}">{progress_lines(progress)}</div>'
        costs = skeleton(slot("cm", m["path"])) if pending[1] else f'<div id="{slot("cm", m["path"])}">{cost_line(cost)}</div>'
        return f"""<div class="item"><div class="text">{tile(m["path"])}<div class="body"><div class="line"><span class="title">{html.escape(m["title"])}</span>
<span class="muted small">{path}</span>{'<span class="tag">Lecture seule</span>' if read_only else ""}{'<span class="tag">Sur votre poste</span>' if m.get("local") else ""}</div>
{f'<div class="muted">{html.escape(m["description"])}</div>' if m.get("description") else ""}{steps}{who}{self.exits_line(m)}{costs}</div></div>
<div class="go">{action}</div></div>"""
