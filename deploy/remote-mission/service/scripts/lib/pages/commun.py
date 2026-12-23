"""Ce que toutes les pages du hub partagent : réponses HTTP, jeton anti-CSRF, bandeau, session de l'utilisateur, journal."""

import html
import json
import re
import sys
import time

import administration
import backends
import mesures
import operations
from hub_pages import asset, card, csrf_field, icon, initials, page

BACKEND_ERRORS = (backends.BackendError,)
SID = re.compile(r"^[a-f0-9]{32}$")
PUBLICATION = "Publication sur GitLab"
MODES = ("simple", "expert")  # mode simple par défaut : l'essentiel, des mots de tous les jours
UNKNOWN_MISSION = ("Mission inconnue", "Cette mission n'existe pas ou ne vous est pas ouverte dans GitLab.", 404)
VERBS = {"publier": "Publication", "arreter": "Arrêt", "supprimer": "Suppression", "quitter": "Déconnexion",
         "ouvrir": "Ouverture", "enregistrer": "Enregistrement dans GitLab", "suite": "Lancement", "commentaire": "Envoi",
         "passer": "Passation"}


def audit(event: str, **fields) -> None:
    """Journal du hub : qui, quoi, quelle session ; jamais le contenu."""
    mesures.count(event)
    print(json.dumps({"t": int(time.time()), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


def notice_of(op: operations.Operation) -> dict | None:
    """Notification du résultat d'une action finie ({message, kind}) ; None s'il n'y a rien à dire."""
    if op.status == operations.DONE and op.notice:
        return {"message": op.notice, "kind": "ok"}
    if op.status == operations.FAILED:
        return {"message": f"{VERBS.get(op.kind, 'Action')} impossible : {op.error}", "kind": "err"}
    if op.status == operations.CONFIRM:
        return {"message": "Du travail n’est pas publié : confirmez la suppression sur la carte de la session.", "kind": "warn"}
    return None


class Page:
    def send(self, code: int, body: bytes = b"", kind: str = "text/plain; charset=utf-8", headers=(),
             referrer: str = "no-referrer") -> None:
        self.send_response(code)
        for key, value in [("Content-Type", kind), ("Content-Length", str(len(body))),
                           ("Cache-Control", "no-store"), ("Referrer-Policy", referrer),
                           ("X-Content-Type-Options", "nosniff"), *headers]:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def csp(self) -> str:
        """Scripts et styles du hub seulement (aucun script en ligne, aucun eval), requêtes htmx vers le hub seul."""
        return ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                "form-action 'self' " + self.hub.url + " " + self.hub.session_url("*").replace("s-*.", "*.")
                + "; frame-ancestors 'none'; base-uri 'none'")

    def html(self, title: str, body: str, code: int = 200, headers=(), bar: str = "", tour: dict | None = None,
             notices: list[dict] | None = None, more: tuple[str, ...] = ()) -> None:
        self.send(code, page(title, body, bar, tour=tour, notices=notices, more=more), "text/html; charset=utf-8",
                  [("Content-Security-Policy", self.csp()), ("X-Frame-Options", "DENY"), *headers], referrer="same-origin")

    def fragment(self, body: str, code: int = 200, headers=()) -> None:
        """Morceau de page pour htmx (carte, étapes, données lentes de l'accueil)."""
        self.send(code, body.encode("utf-8"), "text/html; charset=utf-8",
                  [("Content-Security-Policy", self.csp()), ("Vary", "HX-Request"), *headers], referrer="same-origin")

    def htmx(self) -> bool:
        return self.headers.get("HX-Request") == "true"

    def static(self, path: str) -> None:
        """Fichiers du hub (htmx, Driver.js, hub.js) : adresse versionnée par empreinte, gardés un an."""
        parts = path.split("/")
        found = asset(parts[3]) if len(parts) == 4 else None
        if not found or found[0] != path:
            return self.send(404, "inconnu\n".encode())
        self.send_response(200)
        for key, value in [("Content-Type", found[2]), ("Content-Length", str(len(found[1]))),
                           ("Cache-Control", "public, max-age=31536000, immutable"), ("X-Content-Type-Options", "nosniff"),
                           ("Cross-Origin-Resource-Policy", "same-origin")]:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(found[1])

    def fail(self, title: str, text: str, code: int) -> None:
        """Erreur lisible : titre, explication, retour aux missions."""
        if self.scripted():
            return self.json(code, {"error": text})
        self.html(title, card(html.escape(title), f'<p class="muted">{html.escape(text)}</p>',
                              '<a class="btn primary" href="/">Retour aux missions</a>'), code)

    def scripted(self) -> bool:
        """Création lancée par documents.js : réponses en JSON (adresse ou erreur) au lieu de pages."""
        return self.headers.get("X-Myskills-Creation") == "1"

    def json(self, code: int, data: dict) -> None:
        self.send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def redirect(self, location: str, headers=()) -> None:
        if self.scripted():
            return self.json(200, {"location": location})
        self.send(303, b"", headers=[("Location", location), *headers])

    def host(self) -> str:
        return (self.headers.get("Host") or "").split(":")[0].lower()

    def csrf(self, login_id: str) -> str:
        """Jeton anti-CSRF de la connexion, prêt à mettre dans une page."""
        return html.escape(self.hub.signer.token("csrf", login_id))

    def csrf_field(self, login_id: str) -> str:
        return csrf_field(self.csrf(login_id))

    def notices(self, user: str) -> list[dict]:
        """Résultats d'actions finies depuis la dernière page (publication, arrêt, suppression), une fois chacun."""
        return [n for n in (notice_of(op) for op in self.hub.operations.unannounced(user)) if n]

    def simple(self) -> bool:
        """Mode simple (par défaut) ou expert, choisi par l'utilisateur dans le bandeau (cookie, rien de secret)."""
        return self.hub.read_cookie(self.headers.get("Cookie"), "mode") != "expert"

    def bar(self, login_id: str, login: dict, home: bool = False) -> str:
        """Bandeau : mode simple ou expert, aide, visite guidée (accueil), utilisateur, déconnexion."""
        csrf = self.csrf(login_id)
        simple = self.simple()
        modes = "".join(f'<button name="mode" value="{key}" aria-pressed="{"true" if (key == "simple") == simple else "false"}">'
                        f'{key.capitalize()}</button>' for key in MODES)
        visit = (f'<button class="btn quiet" type="button" id="visite" title="Revoir la visite guidée">'
                 f'{icon("flag")}<span class="who-text">Visite guidée</span></button>' if home else "")
        admin = (f'<a class="btn quiet" href="/administration">{icon("server")}<span class="who-text">Administration</span></a>'
                 if home and administration.allowed(self.hub.hub, login["user"]) else "")
        alerts = (f'<button class="btn quiet" type="button" id="alertes" aria-pressed="false" hidden>{icon("bell")}'
                  '<span class="who-text">Me prévenir</span></button>' if home else "")
        return (f'<div class="me"><form class="mode" method="post" action="/mode" data-tour="mode" '
                f'aria-label="Affichage">{csrf_field(csrf)}{modes}</form>'
                f'<a class="btn quiet" href="/aide">{icon("help")}<span class="who-text">Aide</span></a>{admin}{alerts}{visit}'
                f'<span class="avatar">{html.escape(initials(login["user"]))}</span>'
                f'<span class="who-text"><span class="name">{html.escape(login["name"])}</span><br><span class="muted small">'
                f'{html.escape(login["user"])} · via GitLab</span></span>'
                f'<form method="post" action="/deconnexion">{csrf_field(csrf)}'
                '<button class="btn">Se déconnecter</button></form></div>')

    def own(self, sid: str, login: dict) -> dict | None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        return record if record and record["owner"] == login["user"] else None

    def title_of(self, record: dict, login: dict) -> str | None:
        if record.get("ephemeral"):
            return record["ephemeral"]["title"]
        rows, _ = self.hub.missions(login)
        return next((m["title"] for m in rows if m["path"] == record["mission"]), None)
