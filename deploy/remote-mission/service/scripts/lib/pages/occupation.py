"""Administration du hub (hub.admins) : occupation, coûts et mise en pause, sans le contenu des sessions."""

import administration
from pages.commun import Page, SID, audit, notice_of

class Occupation(Page):
    def administration(self, login_id: str, login: dict) -> None:
        """Occupation du service (hub.admins) : toutes les sessions, sans leur contenu."""
        if not administration.allowed(self.hub.hub, login["user"]):
            return self.send(404, "inconnu\n".encode())
        hub, records = self.hub, self.hub.backend.all()
        ops = {r["id"]: hub.operations.of_key("session:" + r["id"]) for r in records}
        token = self.csrf_field(login_id)
        audit("administration", user=login["user"])
        self.html("Administration", administration.page(
            records, hub.costs(records), hub.backend.free(), token, hub.backend.can_sleep,
            {sid: op.label() + "…" for sid, op in ops.items() if op and not op.done}, set(hub.revoked), hub.days),
            bar=self.bar(login_id, login),
            notices=[n for n in (notice_of(op) for op in hub.operations.unannounced(login["user"], ("arreter",))) if n])

    def admin_pause(self, sid: str, login: dict) -> None:
        if not administration.allowed(self.hub.hub, login["user"]):
            return self.send(404, "inconnu\n".encode())
        record = self.hub.backend.get(sid) if SID.match(sid) else None
        if not record or not self.hub.backend.can_sleep:
            return self.send(404, "session introuvable ou arrêt non pris en charge\n".encode())
        audit("pause_administrateur", user=login["user"], session=sid, owner=record["owner"])
        self.hub.stop_later(record, login["user"])
        self.redirect("/administration")
