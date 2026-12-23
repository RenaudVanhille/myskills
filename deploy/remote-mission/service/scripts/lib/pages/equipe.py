"""Travail à plusieurs sur une mission : relecteurs invités, commentaires, passation à un collègue."""

import html

import access
import commentaires
import passations
import relecteurs
from hub_pages import when
from pages.commun import Page, SID, audit, notice_of

class Equipe(Page):
    def comments_page(self, sid: str, login_id: str, login: dict) -> None:
        """Commentaires d'une session : un relecteur en ajoute, le propriétaire les transmet à l'agent ou les écarte."""
        record = self.hub.backend.get(sid)
        owner = bool(record) and record["owner"] == login["user"]
        if not record or record.get("ephemeral") or not (owner and not self.hub.refusal(record, login["user"])
                                                        or self.hub.reader_ok(record, login["user"])):
            return self.fail("Session introuvable", "Cette session n'existe plus, ou vous n'y êtes pas invité.", 404)
        token = self.csrf_field(login_id)
        act = lambda action, ids, label, kind="": (  # noqa: E731
            f'<form method="post" action="/sessions/{sid}/commentaires">{token}<input type="hidden" name="action" value="{action}">'
            f'<input type="hidden" name="ids" value="{html.escape(ids)}"><button class="btn small{kind}">{label}</button></form>')
        listed = self.hub.comments_of(record)
        marks = {commentaires.NEW: "", commentaires.SENT: "Transmis à l’agent", commentaires.DROPPED: "Écarté"}
        rows = []
        for c in reversed(listed or []):
            ident = str(c.get("id") or "")
            state = str(c.get("status") or "")
            todo = (f'<div class="actions">{act("transmettre", ident, "Transmettre à l’agent", " primary")}{act("ecarter", ident, "Écarter")}</div>'
                    if owner and state == commentaires.NEW else f'<div class="muted small">{marks.get(state, "")}</div>')
            stamp = c.get("time") if isinstance(c.get("time"), int) else 0
            rows.append(f'<article class="card"><div class="muted small">{html.escape(str(c.get("user") or "?"))} · {when(stamp)}</div>'
                        f'<p class="comment">{html.escape(str(c.get("text") or ""))}</p>{todo}</article>')
        new = [str(c.get("id")) for c in listed or [] if c.get("status") == commentaires.NEW]
        whole = act("transmettre", ",".join(new), f"Transmettre les {len(new)} nouveaux", " primary") if owner and len(new) > 1 else ""
        empty = ("La session est en pause ou démarre : ses commentaires s’affichent quand elle est active." if listed is None
                 else "Aucun commentaire pour l’instant.")
        write = "" if owner else (f"""<form method="post" action="/sessions/{sid}/commentaires" class="wizard-form">{token}
<input type="hidden" name="action" value="ajouter"><fieldset class="fields"><legend>Votre commentaire</legend>
<label for="texte" class="sr">Commentaire</label><textarea id="texte" name="texte" required maxlength="{commentaires.MAX_TEXT}" rows="4"
 placeholder="Ex. La reprise des données n’est pas chiffrée dans le lot 2"></textarea>
<span class="muted small">{html.escape(record["owner"])} le relit et décide de le transmettre à l’agent. Les autres relecteurs le voient aussi.</span></fieldset>
<div class="end"><button class="btn primary">Envoyer</button></div></form>""")
        self.html("Commentaires", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Commentaires des relecteurs</h1><p class="muted">{html.escape(self.title_of(record, login) or record["mission"])}</p></div>
{write}{whole}{"".join(rows) or f'<p class="muted">{empty}</p>'}</main>""", bar=self.bar(login_id, login),
                  notices=[n for n in (notice_of(op) for op in self.hub.operations.unannounced(login["user"], ("commentaire",))) if n])

    def comment(self, sid: str, login: dict, form: dict) -> None:
        record = self.hub.backend.get(sid) if SID.match(sid or "") else None
        action, user = form.get("action", ""), login["user"]
        owner = bool(record) and record["owner"] == user
        if not record or record.get("ephemeral") or not (
                action == "ajouter" and self.hub.reader_ok(record, user)
                or action in ("transmettre", "ecarter") and owner and not self.hub.refusal(record, user)):
            audit("commentaire_refuse", user=user, session=sid)
            return self.send(403, "session introuvable ou action réservée\n".encode())
        ids = [i for i in form.get("ids", "").split(",") if i][:commentaires.MAX_COMMENTS]
        fields = {"user": user, "text": form.get("texte", "")} if action == "ajouter" else {"ids": ids}
        notice = {"ajouter": "Commentaire envoyé", "transmettre": "Transmis à l’agent", "ecarter": "Commentaire écarté"}[action]
        op, _ = self.hub.comment_later(record, user, action, notice, **fields)
        self.redirect(f"/operations/{op.id}")

    def pass_record(self, sid: str, login: dict) -> dict | None:
        record = self.own(sid, login)
        return record if record and not record.get("ephemeral") and not self.hub.refusal(record, login["user"]) else None

    def pass_page(self, sid: str, login_id: str, login: dict) -> None:
        record = self.pass_record(sid, login)
        if not record:
            return self.fail("Session introuvable", "Cette session n'existe plus, n'est pas la vôtre, ou n'est pas dans GitLab.", 404)
        self.html("Passer la main", passations.page(self.title_of(record, login) or record["mission"], sid,
                                                    self.csrf(login_id),
                                                    self.hub.passations.given(record["mission"], login["user"])), bar=self.bar(login_id, login))

    def pass_on(self, sid: str, login_id: str, login: dict, name: str, cancel: bool) -> None:
        """Le propriétaire passe la main à un collègue qui peut ouvrir une session sur la mission, ou annule."""
        record, name = self.pass_record(sid, login), name.strip().lstrip("@").lower()
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if cancel:
            try:
                self.hub.passations.drop(record["mission"], owner=login["user"])
            except relecteurs.StoreError as error:
                return self.fail("Passation non annulée", str(error), 503)
            return self.redirect(f"/sessions/{sid}/passation")
        if not relecteurs.USER.match(name) or name == login["user"].lower():
            return self.fail("Passation refusée", "Donnez le nom d'utilisateur GitLab d'une autre personne.", 400)
        refused = access.check(self.hub.config, record["mission"], name, write=True, action="start")
        if refused:
            return self.fail("Passation refusée", f"{name} ne peut pas travailler sur cette mission : {refused}", 403)
        if any(r["mission"] == record["mission"] and r["owner"].lower() == name for r in self.hub.backend.all()):
            return self.fail("Passation refusée", f"{name} a déjà une session sur cette mission. Son travail et le vôtre se rejoignent "
                             "dans GitLab, par vos demandes de fusion.", 409)
        op, _ = self.hub.pass_later(record, login["name"], name)
        self.redirect(f"/operations/{op.id}")

    def take_over(self, mission: str, owner: str, login: dict, refuse: bool) -> None:
        """Le collègue accepte la passation : sa session s'ouvre sur le travail publié ; ou il la refuse."""
        found = next((p for p in self.hub.passations.received(login["user"]) if (p["mission"], p["owner"]) == (mission, owner)), None)
        if not found:
            return self.fail("Passation introuvable", "Elle a été annulée ou a expiré.", 404)
        if any(r["mission"] == mission and r["owner"] == login["user"] for r in self.hub.backend.all()) and not refuse:
            return self.fail("Session déjà ouverte", "Vous avez déjà une session sur cette mission. Publiez son travail et supprimez-la, "
                             "puis reprenez la mission.", 409)
        try:
            if refuse:
                self.hub.passations.drop(mission, owner=owner, to=login["user"])
            else:
                self.hub.passations.accept(mission, owner, login["user"])
        except relecteurs.StoreError as error:
            return self.fail("Passation impossible", str(error), 503)
        audit("passation_refusee" if refuse else "passation_acceptee", user=login["user"], mission=mission, de=owner)
        return self.redirect("/") if refuse else self.open_session(mission, login)

    def invite(self, sid: str, login: dict, name: str, remove: bool) -> None:
        """Le propriétaire invite (ou retire) un relecteur : utilisateur GitLab qui peut voir la mission."""
        record = self.own(sid, login)
        name = name.strip().lstrip("@").lower()
        if not record:
            return self.send(403, "session introuvable\n".encode())
        if record.get("ephemeral"):
            return self.fail("Relecteur refusé", "Une mission éphémère n'a pas de relecteur : elle n'est pas dans GitLab.", 400)
        if not relecteurs.USER.match(name) or name == login["user"]:
            return self.fail("Relecteur refusé", "Donnez le nom d'utilisateur GitLab d'une autre personne.", 400)
        if remove:
            try:
                self.hub.readers.remove(sid, name)
            except relecteurs.StoreError as error:
                audit("relecteur_echec", user=login["user"], session=sid, erreur=str(error)[:200])
                return self.fail("Relecteur non retiré", "Le hub n'a pas pu enregistrer le retrait. Réessayez plus tard ; "
                                 "si cela persiste, prévenez l'administrateur.", 503)
            audit("relecteur_retire", user=login["user"], session=sid, relecteur=name)
            return self.redirect("/")
        refused = access.check(self.hub.config, record["mission"], name, write=False)
        if refused:
            return self.fail("Relecteur refusé", f"{name} ne peut pas voir cette mission dans GitLab : {refused}", 403)
        try:
            self.hub.readers.add(sid, name)
        except ValueError as error:
            return self.fail("Relecteur refusé", str(error), 400)
        except relecteurs.StoreError as error:
            audit("relecteur_echec", user=login["user"], session=sid, erreur=str(error)[:200])
            return self.fail("Relecteur non invité", "Le hub n'a pas pu enregistrer l'invitation. Réessayez plus tard ; "
                             "si cela persiste, prévenez l'administrateur.", 503)
        audit("relecteur_invite", user=login["user"], session=sid, relecteur=name, mission=record["mission"])
        self.redirect("/")
