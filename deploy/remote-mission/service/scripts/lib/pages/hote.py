"""Hôte d'une session (s-ID) : ticket, cookie, lecture seule, déconnexion et relais vers l'interface."""

import base64
import html
import json
import threading
import time
from urllib.parse import parse_qs, urlparse

import demarrage
import recherche_web
import relay
import relecteurs
from hub_pages import card, page
from pages.actions import ENTRY_PAGES
from pages.commun import Page, audit

# Service worker d'OpenCode 2.x (Workbox, /sw.js) : il sert sa page en cache à toute navigation de l'adresse de la
# session, sauf /api et /_assets. L'entrée par ticket (/_hub/entrer), la page d'attente du réveil, la connexion
# après expiration du cookie et les pages /_myskills/ n'atteindraient plus le hub. Le hub ne relaie donc jamais
# /sw.js : il sert ce script, qui vide les caches et se désinscrit (et remplace, à sa mise à jour, celui déjà
# installé). Pas de rechargement des onglets : l'interface le réinscrit à chaque chargement, une boucle naîtrait.
SW_KILL = b"""self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil((async () => {
  for (const key of await caches.keys()) await caches.delete(key);
  await self.registration.unregister();
})()));
"""


class Hote(Page):
    def session(self, sid: str) -> None:
        url = urlparse(self.path)
        if url.path == "/sw.js":  # avant le cookie : la mise à jour d'un service worker déjà installé doit l'atteindre
            return self.send(200, SW_KILL, "text/javascript; charset=utf-8",
                             [("Content-Security-Policy", "default-src 'none'"), ("Service-Worker-Allowed", "/")])
        record = self.hub.backend.get(sid)
        if url.path == "/_hub/entrer":
            user, role, login_id = self.hub.take_ticket(parse_qs(url.query).get("ticket", [""])[0], sid)
            reader = role == relecteurs.READER
            if not user or not record or (not self.hub.reader_ok(record, user) if reader else record["owner"] != user):
                audit("ticket_refuse", session=sid)
                return self.send(403, "ticket invalide ou expiré\n".encode())
            cookie = self.hub.session_cookie(sid, user, login_id, reader)
            audit("entree_relecteur" if reader else "entree", user=user, session=sid, mission=record["mission"])
            if reader:  # lecture de la conversation, jamais l'interface d'OpenCode
                return self.redirect("/_myskills/lecture", [cookie])
            threading.Thread(target=self.hub.prepare, args=(record,), daemon=True).start()  # copie ou publication
            target = ENTRY_PAGES.get((parse_qs(url.query).get("page") or [""])[0], "/")
            return self.redirect(target, [cookie])
        data = self.hub.signer.read("session", self.hub.read_cookie(self.headers.get("Cookie"), "msk_s"))
        if data and data.get("l") in self.hub.closed:  # déconnecté du hub : la session aussi
            data = None
        if sid in self.hub.revoked:
            return self.send(403, "session fermée : droit d'écriture retiré dans GitLab\n".encode())
        if url.path.startswith("/_gate/"):  # appels de la porte : réservés au hub, jamais relayés pour le navigateur
            return self.send(404, "inconnu\n".encode())
        if data and data.get("r") == relecteurs.READER and data.get("s") == sid:
            return self.read_only(record, data, url.path)
        if not data or data.get("s") != sid or not record or record["owner"] != data.get("u"):
            if self.command == "GET" and "text/html" in (self.headers.get("Accept") or "") and record:
                return self.redirect(f"{self.hub.url}/entrer/{sid}")
            return self.send(401, "session : connexion requise\n".encode())
        if url.path == "/_hub/quitter":
            return self.leave(record)
        if url.path == "/_hub/activite" and self.command == "GET":  # onglet de la session : pas un usage, voir activity
            self.hub.watched[sid] = time.time()
            return self.send(200, json.dumps(self.hub.activity(record) if record.get("awake", True) else {"busy": False, "review": False}).encode(),
                             "application/json", self.hub.renewed_cookie(record, data))
        self.relay(record, data)

    def read_only(self, record: dict | None, data: dict, path: str) -> None:
        """Relecteur : invitation et droit de lecture revus à chaque requête, lectures de la liste fermée seulement."""
        user = data.get("u", "")
        if path == "/_hub/quitter":
            return self.send(200, json.dumps({"next": self.hub.url + "/"}).encode(), "application/json",
                             [("Set-Cookie", self.hub.cookie("msk_s", "", 0))])
        if not self.hub.reader_ok(record, user):
            return self.send(403, "lecture fermée : invitation retirée ou droit de lecture perdu dans GitLab\n".encode())
        if path in ("/", ""):
            return self.redirect("/_myskills/lecture")
        if not relecteurs.allowed(self.command, path):
            audit("relecteur_refuse", user=user, session=record["id"], methode=self.command, chemin=path[:80])
            return self.send(403, "lecture seule : action réservée au propriétaire de la session\n".encode())
        self.relay(record, data, reader=True)

    def leave(self, record: dict) -> None:
        """Déconnecter (bouton ajouté par la porte) : requête du script de la page, même origine, en-tête propre.

        Répond tout de suite avec la page de suivi de l'action, au hub : publication, puis mise en veille (backend
        qui sait l'endormir : kubernetes). L'espace reste sur ses volumes ; la session redémarre à la prochaine entrée."""
        origin = self.headers.get("Origin")
        if (self.command != "POST" or self.headers.get("X-Myskills-Quitter") != "1"
                or (origin and urlparse(origin).netloc != self.headers.get("Host", ""))):
            return self.send(403, "déconnexion refusée : bouton de la session attendu\n".encode())
        op, _ = self.hub.stop_later(record, record["owner"], leaving=True)  # suivie sur la page de l'action, au hub
        self.send(200, json.dumps({"next": f"{self.hub.url}/operations/{op.id}"}, ensure_ascii=False).encode(),
                  "application/json; charset=utf-8", [("Set-Cookie", self.hub.cookie("msk_s", "", 0))])

    def relay(self, record: dict, data: dict, reader: bool = False) -> None:
        self.record = record  # page d'attente (unreachable) : étapes et durée du démarrage de cette session
        if not reader:  # dernière requête du propriétaire : mise en veille après inactivité (un relecteur ne la retarde pas)
            self.hub.seen[record["id"]] = time.time()
        if not reader and time.time() - self.hub.used.get(record["id"], 0) > 3600:  # dernier usage, pour la durée de conservation
            self.hub.used[record["id"]] = time.time()
            threading.Thread(target=self.hub.touch, args=(record,), daemon=True).start()
        known = self.hub.saves.get(record["id"], {})
        if time.time() - known.get("checked", 0) > 60:  # session éveillée : état de sauvegarde rafraîchi
            with self.hub.lock:
                self.hub.saves.setdefault(record["id"], {})["checked"] = int(time.time())
            threading.Thread(target=self.hub.refresh, args=(record,), daemon=True).start()
        target = self.hub.backend.upstream(record)
        headers = {"X-Forwarded-Proto": urlparse(self.hub.url).scheme, "X-Forwarded-Host": self.headers.get("Host", ""),
                   # rôle posé par le hub seul (celui du navigateur est retiré par relay.forward), vérifié par la porte
                   relecteurs.ROLE_HEADER: relecteurs.READER if reader else relecteurs.OWNER}
        # Recherche web : choix de la mission relu maintenant (un topic retiré la coupe). L'en-tête part toujours, à 0
        # ailleurs : celui du navigateur ne passe jamais, quelle que soit l'écriture du chemin.
        opened = self.path.startswith(recherche_web.API) and not reader and self.hub.web_opened(record["mission"])
        headers[recherche_web.HEADER] = "1" if opened else "0"
        if target.get("password"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"opencode:{target['password']}".encode()).decode()
        if target.get("key"):
            path = (urlparse(target["url"]).path.rstrip("/") + self.path) or "/"
            headers[relay.HEADER] = relay.sign(target["key"], self.command, path)
        ours = self.hub.prefix + "msk"
        with self.hub.lock:
            self.hub.flows[self] = (data.get("l", ""), record["id"])
        try:
            if data.get("l") in self.hub.closed or record["id"] in self.hub.revoked:  # fermée depuis le contrôle du cookie
                self.close_connection = True
                return self.send(401, "session : connexion requise\n".encode())
            relay.forward(self, target["url"], headers, keep_cookie=lambda name: not name.startswith(ours),
                          keep_set_cookie=lambda value: not value.lstrip().startswith(ours),
                          extra=self.hub.renewed_cookie(record, data))
        finally:
            with self.hub.lock:
                self.hub.flows.pop(self, None)

    def unreachable(self, error: OSError) -> None:
        """Session injoignable (création ou démarrage à froid) : page qui se recharge pour le navigateur."""
        if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
            sid, now = getattr(self, "record", {}).get("id", ""), time.time()
            first, last = self.hub.waking.get(sid, (now, now))
            if now - last > 60:  # attente précédente finie : nouveau démarrage
                first = now
            self.hub.waking[sid] = (first, now)
            blocked = self.hub.backend.trouble(sid) if now - first >= 10 else ""  # démarrage normal : rien à demander
            body = page("Session", card(
                "Votre session démarre",
                f'<p class="muted">{html.escape(demarrage.elapsed(now - first))}. {html.escape(demarrage.USUAL)} '
                "Cette page se recharge toute seule et ouvre la mission dès qu'elle est prête.</p>"
                + demarrage.trouble(blocked)
                + demarrage.steps("conteneur", ephemeral=bool(getattr(self, "record", {}).get("ephemeral"))),
                f'<a class="btn" href="{html.escape(self.hub.url)}/">Retour aux missions</a>'),
                home=self.hub.url + "/", scripts=False).replace(b"<head>", b'<head><meta http-equiv="refresh" content="5">', 1)
            return self.send(503, body, "text/html; charset=utf-8", [("Retry-After", "5")])
        self.send(502, f"session injoignable : {type(error).__name__}\n".encode())
