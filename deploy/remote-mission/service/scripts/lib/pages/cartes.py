"""Carte d'une session sur l'accueil (propriétaire ou relecteur), relue seule après une action."""

import html
import json
import time

import avancement
import creation
import operations
from hub_pages import (
    ago, budget_line, csrf_field, ephemeral_state, icon, plain, progress_lines, readers_pop, remedy, save_state, skeleton, tile, tip, when)
from pages.commun import Page, VERBS, notice_of

class Cartes(Page):
    def session_card(self, s: dict, title: str | None, csrf: str, cost: dict | None = None, pending: bool = False) -> str:
        """Carte d'une session de l'utilisateur ; action en cours : étape affichée, carte relue toutes les 2 s (htmx)."""
        sid, mission = s["id"], html.escape(s["mission"])
        state = self.hub.saves.get(sid)
        op = self.hub.operations.of_key("session:" + sid)
        running = bool(op and not op.done)
        simple = self.simple()
        temporary = bool(s.get("ephemeral"))
        kind, text = (ephemeral_state if temporary else save_state)(state, sid in self.hub.copying, simple)
        branch = self.hub.hub["backend"].get("branch_prefix", "session/") + s["owner"]
        todo = "" if temporary else remedy(state, branch, simple) if kind in ("err", "warn") or (kind == "muted" and sid not in self.hub.copying) else ""
        if running:
            kind, text, todo = "run", f"{op.label()}…", "L’action continue même si vous quittez la page."
        elif op and op.status == operations.FAILED and time.time() - op.finished < 600:
            kind, text, todo = "err", f"{VERBS.get(op.kind, 'Action')} impossible : {op.error}", plain(op.hint) if simple else op.hint
        todo = f'<div class="hint">{html.escape(todo)}</div>' if todo else ""
        mark = '<span class="spinner" aria-hidden="true"></span>' if kind == "run" else icon(kind)
        badge = ""
        if "awake" in s:
            badge = (f'<span class="badge on">{"Actif" if simple else "Active"}</span>' if s["awake"]
                     else f'<span class="badge">{"En pause" if simple else "En veille"}</span>')
        token = csrf_field(csrf)
        act = f'hx-target="#s-{sid}" hx-swap="outerHTML" hx-disabled-elt="find button"'
        stop = ""
        if s.get("awake") and self.hub.backend.can_sleep:  # sinon mise à zéro par la plateforme
            stop = (f'<form method="post" action="/sessions/{sid}/arreter" hx-post="/sessions/{sid}/arreter" {act}>{token}'
                    f'<button>{icon("pause")}<span>{"Mettre en pause" if simple else "Arrêter"}<small>'
                    f'{"Reprise à la prochaine entrée" if temporary else "Envoie puis met en pause" if simple else "Publie puis arrête"} ; l’espace est gardé</small></span></button></form>')
        follow = (f'<a href="/sessions/{sid}/suite">{icon("refresh")}<span>Lancer une suite<small>Évolution, restitution... dans une nouvelle '
                  'conversation</small></span></a>' if self.hub.layer_of(s).get("follow_ups") else "")
        if not temporary:
            follow += (f'<a href="/sessions/{sid}/passation">{icon("arrow")}<span>Passer la main<small>Un collègue reprend la mission, avec un '
                       'résumé de l’agent</small></span></a>')
        comments = (state or {}).get("comments")
        comments = comments if isinstance(comments, int) and not isinstance(comments, bool) and comments > 0 else 0
        remarks = (f'<div class="status warn">{icon("comment")}<div><a href="/sessions/{sid}/commentaires">{comments} commentaire'
                   f'{"s" if comments > 1 else ""} de relecteur à lire</a></div></div>' if comments else "")
        if self.hub.readers.of(sid):
            follow += (f'<a href="/sessions/{sid}/commentaires">{icon("comment")}<span>Commentaires<small>Remarques des relecteurs, à '
                       'transmettre à l’agent</small></span></a>')
        link = self.hub.merge_request_url(s["mission"], state)
        review = (f'<a href="{html.escape(link)}" target="_blank" rel="noopener noreferrer">{icon("merge", 14)}'
                  f'Demande de fusion !{int(state["merge_request"])}</a>' if link else "")
        used = s.get("last_used") or s["created"]
        days = self.hub.days(s)
        left = used + days * 86400 - time.time()
        expiry = (f'<div class="expire">{icon("clock", 14)}Supprimée {when(used + days * 86400)} si elle reste inutilisée</div>'
                  if temporary or left < 7 * 86400 else "")
        confirm = ""
        if op and op.status == operations.CONFIRM:
            post = f'<form method="post" action="/sessions/{sid}/supprimer" hx-post="/sessions/{sid}/supprimer" {act}>{token}'
            confirm = (f'<div class="confirm" role="alert"><div><b>Supprimer cette session ?</b></div>'
                       f'<p class="small">Le travail non publié sur GitLab sera perdu si vous supprimez sans publier '
                       f'({html.escape(op.error)}). Ce qui est déjà publié reste sur la branche {html.escape(branch)}.</p>'
                       f'<div class="actions"><form method="post" action="/sessions/{sid}/garder" hx-post="/sessions/{sid}/garder" {act}>'
                       f'{token}<button class="btn small">Garder la session</button></form>'
                       f'{post}<button class="btn small">Publier puis supprimer</button></form>'
                       f'{post}<input type="hidden" name="confirmer" value="1"><button class="btn small danger">Supprimer sans publier'
                       '</button></form></div></div>')
            if temporary:
                confirm = (f'<div class="confirm" role="alert"><div><b>Supprimer cette mission éphémère ?</b></div>'
                           f'<p class="small">Elle n’est pas dans GitLab : ce que vous n’avez pas téléchargé sera perdu '
                           f'({html.escape(op.error)}).</p>'
                           f'<div class="actions"><form method="post" action="/sessions/{sid}/garder" hx-post="/sessions/{sid}/garder" {act}>'
                           f'{token}<button class="btn small">Garder la session</button></form>'
                           f'<a class="btn small" href="/entrer/{sid}?page=fichiers">Télécharger d’abord</a>'
                           f'{post}<input type="hidden" name="confirmer" value="1"><button class="btn small danger">Supprimer définitivement'
                           '</button></form></div></div>')
        poll = f' hx-get="/sessions/{sid}/carte" hx-trigger="every 2s" hx-swap="outerHTML"' if running else ""
        costs = skeleton(f"cs-{sid}") if pending else f'<div id="cs-{sid}">{budget_line(cost)}</div>'
        disabled = " disabled" if running else ""
        meta = (f'<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span>'
                f'<span>{icon("branch", 14)}{html.escape(branch)}</span>{review}</div>')
        about = ""
        if simple:  # branche, demande de fusion et coût repliés : l'essentiel reste visible
            about = (f'<details class="tech"><summary>Détails techniques</summary>{costs}{meta}</details>')
            costs, meta = "", f'<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span></div>'
            if kind in ("ok", "warn"):
                text_tip = tip("<b>Envoyer</b> : vos changements partent dans GitLab, sur votre copie de la mission, et une "
                               "demande de validation est ouverte pour l’équipe. Rien n’est perdu en attendant.", "Qu’est-ce qu’envoyer ?")
            else:
                text_tip = ""
        else:
            text_tip = ""
        if temporary:
            text_tip = ""
            costs = costs or (skeleton(f"cs-{sid}") if pending else f'<div id="cs-{sid}">{budget_line(cost)}</div>')
            about, meta = "", f'<div class="meta"><span>{icon("clock", 14)}Utilisée {ago(used)}</span></div>'
        mr = " ; une demande de fusion GitLab est ouverte ou mise à jour" if self.hub.hub.get("merge_requests", True) else ""
        send = (("Envoyer", "Envoyer dans GitLab", "Note pour l’équipe",
                 f"Vos changements partent dans GitLab{' et une demande de validation est ouverte pour l’équipe' if mr else ''}.")
                if simple else ("Publier", "Publier sur GitLab", "Message du commit",
                                f"Utilisé s’il y a des changements à publier sur {html.escape(branch)}{mr}."))
        save = (f'''<a class="btn" href="/entrer/{sid}?page=fichiers" title="Page des fichiers, bouton Projet complet">{icon("download")}Télécharger</a>'''
                + (f'<a class="btn" href="/sessions/{sid}/gitlab">{icon("upload")}Enregistrer dans GitLab</a>'
                   if creation.enabled(self.hub.config) else "")
                if temporary else f"""<details class="pop" data-tour="publier"><summary class="btn">{icon("upload")}{send[0]}{icon("chevron", 14)}</summary>
<div class="panel"><form method="post" action="/sessions/{sid}/publier" hx-post="/sessions/{sid}/publier" {act}>{token}
<label for="m-{sid}">{send[2]} <span class="muted">(facultatif)</span></label>
<input id="m-{sid}" name="message" maxlength="200" placeholder="Ex. Revue du lot 2 terminée">
<span class="muted small">{send[3]}</span>
<button class="btn primary"{disabled}>{send[1]}</button></form></div></details>
{readers_pop(self.hub.readers.of(sid), sid, token)}""")
        mission = "Mission éphémère · sans GitLab" if temporary else mission
        return f"""<article class="card session{" busy" if running else ""}" id="s-{sid}"{poll} aria-busy="{"true" if running else "false"}"><div class="row"><div class="ident">{tile(title or s["mission"]) if temporary else tile(s["mission"])}<div>
<div class="title">{html.escape(title or s["mission"])}</div><div class="muted small">{mission}</div></div></div>{badge}</div>
{progress_lines(avancement.clean((state or {}).get("progress")))}
<div class="status {kind}" role="status">{mark}<div><div>{html.escape(text)}{text_tip}</div>{todo}</div></div>{remarks}{confirm}
{costs}{meta}{expiry}
<div class="actions"><a class="btn primary" href="/entrer/{sid}" data-tour="entrer">{"Continuer" if simple else "Entrer"}{icon("arrow")}</a>
{save}
<details class="pop" data-tour="plus"><summary class="btn icon" aria-label="Autres actions" title="Autres actions">{icon("more")}</summary>
<div class="panel menu">{follow}{stop}<form method="post" action="/sessions/{sid}/supprimer" hx-post="/sessions/{sid}/supprimer" {act}>{token}<button class="danger-item"{disabled}>{icon("trash")}
<span>Supprimer<small>Supprime la session et son espace</small></span></button></form></div></details></div>
{about}</article>"""

    def reader_card(self, s: dict, title: str | None) -> str:
        """Session d'un autre où l'utilisateur est relecteur invité."""
        return f"""<article class="card session"><div class="row"><div class="ident">{tile(s["mission"])}<div>
<div class="title">{html.escape(title or s["mission"])}</div><div class="muted small">{html.escape(s["mission"])} · session de {html.escape(s["owner"])}</div></div></div>
<span class="tag">Lecture seule</span></div>
<div class="actions"><a class="btn primary" href="/suivre/{s["id"]}">{icon("eye")}Suivre{icon("arrow")}</a>
<a class="btn" href="/sessions/{s["id"]}/commentaires">{icon("comment")}Commenter</a></div></article>"""

    def after_action(self, record: dict, op: operations.Operation, created: bool, login_id: str, login: dict) -> None:
        """Réponse d'une action lancée : carte de la session (htmx, suivie en direct), sinon retour à l'accueil."""
        if not self.htmx():
            return self.redirect("/")
        headers = [] if created else [("HX-Trigger", json.dumps({"toast": {
            "message": f"Une action est déjà en cours sur cette session : {op.label().lower()}.", "kind": "warn"}}))]  # en-tête : ASCII
        self.fragment(self.session_card(record, self.title_of(record, login), self.csrf(login_id)),
                      headers=headers)

    def card_fragment(self, sid: str, login_id: str, login: dict) -> None:
        """Carte relue par htmx pendant une action ; à la fin, notification du résultat (une fois)."""
        op = self.hub.operations.of_key("session:" + sid)
        record = self.own(sid, login)
        headers = []
        if op and op.done and op.owner == login["user"] and not op.announced:
            op.announced = True
            notice = notice_of(op)
            if notice:
                headers.append(("HX-Trigger", json.dumps({"toast": notice})))
        if not record:  # session supprimée : la page est relue (compteurs, listes)
            return self.fragment("", headers=[*headers, ("HX-Refresh", "true")] if op else headers)
        self.fragment(self.session_card(record, self.title_of(record, login), self.csrf(login_id)),
                      headers=headers)
