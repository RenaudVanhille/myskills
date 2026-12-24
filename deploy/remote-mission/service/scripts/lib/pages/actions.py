"""Actions sur une session : ouvrir, entrer, publier, arrêter, supprimer, et la page qui suit une action."""

import hmac
import html
import threading
import time
from urllib.parse import quote, urlparse

import access
import couches
import demarrage
import operations
import relay
import relecteurs
from hub_pages import card, operation_steps
from pages.commun import BACKEND_ERRORS, PUBLICATION, Page, SID, UNKNOWN_MISSION, VERBS, audit

ENTRY_PAGES = {"fichiers": "/_myskills/fichiers", "relire": "/_myskills/fichiers#relire"}  # /entrer/ID?page= : page de la session ouverte à l'entrée
RETRY = {"enregistrer": "gitlab", "suite": "suite", "commentaire": "commentaires", "passer": "passation"}  # page à reprendre après un échec


class Actions(Page):
    def open_session(self, mission: str, login: dict, kickoff: dict | None = None) -> None:
        mission = mission.strip().strip("/")
        if not self.hub.reachable(mission):
            return self.fail(*UNKNOWN_MISSION)
        row = next((m for m in self.hub.missions(login)[0] if m["path"] == mission), {})
        if row.get("local"):  # mission qui lit du code : menée sur le poste, jamais dans une session du hub
            audit("session_refusee", user=login["user"], mission=mission, raison="mission-locale")
            return self.fail("Mission à mener sur votre poste", "Cette mission lit du code : récupérez son projet GitLab "
                             "sur votre poste et ouvrez-le avec votre agent.", 409)
        refused = access.check(self.hub.config, mission, login["user"], write=True, action="start")
        if refused:
            audit("session_refusee", user=login["user"], mission=mission)
            return self.fail("Accès refusé", refused, 403)
        info = self.hub.config["missions"].get(mission, {})
        layer = self.hub.layers.get(info.get("layer") or couches.default(self.hub.config))
        if layer is None:
            return self.fail("Méthode inconnue", f"La couche « {info.get('layer')} » de cette mission n'est pas installée sur le hub.", 503)
        try:
            existing = next((r for r in self.hub.backend.all() if r["mission"] == mission and r["owner"] == login["user"]), None)
        except BACKEND_ERRORS:
            existing = None
        if existing:  # session déjà là : entrée directe (sorties remises au choix actuel de la mission)
            audit("session_ouverte", user=login["user"], mission=mission, session=existing["id"], couche=layer["id"])
            self.hub.restore(existing)
            self.hub.apply_egress(existing, login["user"])
            if kickoff:
                with self.hub.lock:
                    self.hub.kickoffs[existing["id"]] = kickoff
            return self.redirect(self.hub.session_url(existing["id"]) + "/_hub/entrer?ticket="
                                 + self.hub.ticket(existing["id"], login))
        op, _ = self.hub.open_later(mission, login["user"], layer, kickoff)  # création : suivie sur /operations/<id>
        self.redirect(f"/operations/{op.id}")

    def enter(self, sid: str, login: dict, page: str = "") -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not record or record["owner"] != login["user"]:
            audit("entree_refusee", user=login["user"], session=sid)
            return self.fail("Session introuvable", "Cette session n'existe plus ou n'est pas la vôtre.", 403)
        if not record.get("ephemeral") and not self.hub.reachable(record["mission"]):
            return self.fail(*UNKNOWN_MISSION)
        refused = self.hub.refusal(record, login["user"])
        if refused:
            audit("entree_refusee", user=login["user"], session=sid, mission=record["mission"])
            return self.fail("Accès refusé", refused, 403)
        self.hub.restore(record)
        problem = self.hub.apply_egress(record, login["user"])
        if problem:
            return self.fail("Session non ouverte", problem, 503)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login)
                      + (f"&page={page}" if page in ENTRY_PAGES else ""))

    def follow(self, sid: str, login: dict) -> None:
        """Relecteur invité : entrée en lecture seule (conversation et fichiers), jamais l'interface d'OpenCode."""
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        if not self.hub.reader_ok(record, login["user"]):
            audit("relecture_refusee", user=login["user"], session=sid)
            return self.fail("Lecture impossible", "Vous n'êtes pas (ou plus) invité à relire cette session, ou GitLab "
                             "ne vous ouvre plus la mission.", 403)
        self.redirect(self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login, relecteurs.READER))

    def publish_session(self, sid: str, login_id: str, login: dict, message: str = "") -> None:
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if record.get("ephemeral"):
            return self.fail("Rien à publier", "Une mission éphémère n'est pas dans GitLab : enregistrez-la dans GitLab depuis "
                             "sa carte, ou téléchargez le projet complet.", 400)
        op, created = self.hub.publish_later(record, message)
        self.after_action(record, op, created, login_id, login)

    def stop_session(self, sid: str, login_id: str, login: dict) -> None:
        record = self.own(sid, login)
        if not record or not self.hub.backend.can_sleep:
            return self.send(403 if not record else 404, "session introuvable ou arrêt non pris en charge\n".encode())
        op, created = self.hub.stop_later(record, login["user"])
        self.after_action(record, op, created, login_id, login)

    def delete_session(self, sid: str, login_id: str, login: dict, confirmed: bool) -> None:
        """Supprime la session et son espace ; publie d'abord, et demande confirmation si du travail serait perdu."""
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        op, created = self.hub.delete_later(record, login["user"], confirmed)
        self.after_action(record, op, created, login_id, login)

    def keep_session(self, sid: str, login_id: str, login: dict) -> None:
        """Garder la session (suppression à confirmer abandonnée)."""
        record = self.own(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        self.hub.operations.dismiss("session:" + sid)
        if not self.htmx():
            return self.redirect("/")
        self.fragment(self.session_card(record, self.title_of(record, login), self.csrf(login_id)))

    def operation_state(self, op_id: str, login: dict) -> None:
        """Ouverture d'une session suivie par documents.js : identifiant de la session, ou erreur."""
        op = self.hub.operations.get(op_id, login["user"])
        if not op or op.kind != "ouvrir":
            return self.json(404, {"error": "action introuvable"})
        if op.status == operations.FAILED:
            op.announced = True
            return self.json(200, {"error": op.error})
        return self.json(200, {"sid": op.result.get("sid", "") if op.done else "", "step": op.label()})

    def documents(self, sid: str, login_id: str, login: dict, name: str) -> None:
        """Documents joints à la création : session prête à les recevoir (GET), puis un document relayé en flux vers sa
        porte (PUT), sans copie dans le hub. Mêmes contrôles de nom, de type et de taille que le dépôt dans la session."""
        record = self.own(sid, login)
        put = self.command == "PUT"
        origin = self.headers.get("Origin")
        if put and (origin and origin.rstrip("/") != self.hub.url or not hmac.compare_digest(
                self.headers.get("X-Myskills-Csrf") or "", self.hub.signer.token("csrf", login_id))):
            record = None
        if not record or sid in self.hub.revoked or self.hub.refusal(record, login["user"]):
            self.close_connection = True  # corps non lu
            return self.json(403, {"error": "session introuvable ou fermée"})
        if not put:
            state = self.hub.gate(record, "GET", "/_gate/etat", 10) or {}
            if not state.get("ready") and sid not in self.hub.copying:
                threading.Thread(target=self.hub.prepare, args=(record,), daemon=True).start()
            problem = "" if state.get("ready") else state.get("error") if state.get("stage") else demarrage.TROUBLES.get(
                self.hub.backend.trouble(sid), ("", ""))[1]
            return self.json(200, {"ready": bool(state.get("ready")), "problem": problem or ""})
        self.record = record
        self.hub.seen[sid] = time.time()
        target = self.hub.backend.upstream(record)
        self.path = "/_myskills/api/depot?nom=" + quote(name[:300], safe="")
        audit("depot_creation", user=login["user"], session=sid)
        relay.forward(self, target["url"], {
            relay.HEADER: relay.sign(target["key"], "PUT", (urlparse(target["url"]).path.rstrip("/") + self.path) or "/"),
            relecteurs.ROLE_HEADER: relecteurs.OWNER, "X-Forwarded-Host": urlparse(self.hub.url).netloc, "X-Myskills-Depot": "1"},
            keep_cookie=lambda cookie: False, keep_set_cookie=lambda value: False)

    def operation_page(self, op_id: str, login: dict, partial: bool) -> None:
        """Suivi d'une action (ouverture d'une session, Déconnecter) : étapes relues par htmx toutes les secondes ;
        à la fin, vers la session (ouverture) ou l'accueil ; échec affiché avec la marche à suivre."""
        op = self.hub.operations.get(op_id, login["user"])
        if not op:
            if partial:
                return self.fragment("", headers=[("HX-Redirect", "/")])
            return self.fail("Action introuvable", "Cette action est terminée depuis longtemps ou n'est pas la vôtre.", 404)
        if op.status == operations.DONE or op.status == operations.CONFIRM:
            target = f"/sessions/{op.sid}/commentaires" if op.kind == "commentaire" else "/"
            if op.kind in ("ouvrir", "suite") and op.result.get("sid"):
                sid = op.result["sid"]
                target = self.hub.session_url(sid) + "/_hub/entrer?ticket=" + self.hub.ticket(sid, login)
            if partial:
                return self.fragment("", headers=[("HX-Redirect", target)])
            return self.redirect(target)
        if op.status == operations.FAILED and partial:
            return self.fragment("", headers=[("HX-Refresh", "true")])
        titles = {"ouvrir": f"Ouverture de la session {op.mission}",
                  "quitter": "Publication et arrêt de la session" if PUBLICATION in op.steps else "Arrêt de la session",
                  "arreter": "Arrêt de la session", "publier": "Publication", "supprimer": "Suppression de la session",
                  "enregistrer": "Enregistrement dans GitLab", "suite": "Lancement de la suite", "commentaire": "Envoi des commentaires",
                  "passer": "Passation"}
        if op.status == operations.FAILED:
            op.announced = True
            retry = (f'<form method="post" action="/sessions">'
                     f'{self.csrf_field(self.hub.who(self.headers.get("Cookie"))[0] or "")}'
                     f'<input type="hidden" name="mission" value="{html.escape(op.mission)}"><button class="btn primary">Réessayer</button></form>'
                     if op.kind == "ouvrir" and not op.ephemeral else
                     '<a class="btn primary" href="/missions/nouvelle">Recommencer</a>' if op.kind == "ouvrir" else
                     f'<a class="btn primary" href="/sessions/{op.sid}/{RETRY[op.kind]}">Recommencer</a>'
                     if op.kind in RETRY else
                     (f'<a class="btn primary" href="/entrer/{op.sid}">Entrer dans la session</a>' if op.kind != "supprimer" else ""))
            return self.html("Missions", card(html.escape(f"{VERBS.get(op.kind, 'Action')} impossible"),
                                              f'<p class="alert">{html.escape(op.error)}</p>'
                                              + (f'<p>{html.escape(op.hint)}</p>' if op.hint else "")
                                              + operation_steps(op.steps, op.index, False),
                                              f'{retry}<a class="btn" href="/">Retour aux missions</a>'), 503)
        steps = (f'<div id="etapes" hx-get="/operations/{op.id}/etat" hx-trigger="every 1s" hx-swap="outerHTML">'
                 f'{operation_steps(op.steps, op.index, False)}</div>')
        if partial:
            return self.fragment(steps)
        usual = (" Comptez quelques secondes, puis une minute environ pour le démarrage de la session." if op.kind == "ouvrir"
                 else " Vous pouvez quitter cette page : l’action continue.")
        self.html("Missions", f"""<main class="op"><div class="card" aria-live="polite"><div class="lead"><span class="spinner" aria-hidden="true"></span>
<h1>{html.escape(titles.get(op.kind, "Action en cours"))}</h1></div>
<p class="muted">{html.escape(usual.strip())}</p>{steps}
<div class="actions"><a class="btn" href="/">Retour aux missions</a></div></div></main>""")
