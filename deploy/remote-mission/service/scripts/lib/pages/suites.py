"""Après une mission : lancer une suite, ou enregistrer une mission éphémère dans GitLab."""

import html

import avancement
import creation
from pages.commun import Page

class Suites(Page):
    def follow_page(self, sid: str, login_id: str, login: dict) -> None:
        """Suites d'une mission : le choix et la demande ; l'agent vérifie ensuite que les étapes de départ sont validées."""
        record = self.own(sid, login)
        if record and self.hub.refusal(record, login["user"]):
            record = None
        follow = self.hub.layer_of(record).get("follow_ups") if record else None
        if not follow:
            return self.fail("Aucune suite", "Cette session n'existe plus, n'est pas la vôtre, ou sa méthode n'a pas de suite.", 404)
        title = self.title_of(record, login) or record["mission"]
        choices = "".join(f'<label class="check"><input type="radio" name="suite" value="{html.escape(k)}" required{" checked" if not i else ""}>'
                          f'<span><b>{html.escape(v["label"])}</b><br><span class="muted small">{html.escape(v["description"])}</span></span></label>'
                          for i, (k, v) in enumerate(follow.items()))
        steps = avancement.clean((self.hub.saves.get(sid) or {}).get("progress"))
        warn = ("" if any(i["done"] for i in steps) or not steps else '<p class="alert">Aucune étape de cette mission n’est encore '
                "validée : l’agent vous dira ce qui manque avant de commencer.</p>")
        self.html("Lancer une suite", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Lancer une suite</h1><p class="muted">{html.escape(title)}</p></div>{warn}
<form method="post" action="/sessions/{sid}/suite" class="wizard-form">
{self.csrf_field(login_id)}
<fieldset class="fields"><legend>Que voulez-vous faire ?</legend>{choices}
<label for="demande">Votre demande (facultative)</label><textarea id="demande" name="demande" maxlength="2000" rows="4"
 placeholder="Ex. Ajouter le paiement en trois fois, ou : présenter la solution au comité du 12"></textarea></fieldset>
<p class="muted small">Une nouvelle conversation s’ouvre dans votre espace. Le travail déjà fait ne change pas.</p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary">Lancer</button></div>
</form></main>""", bar=self.bar(login_id, login))

    def start_follow(self, sid: str, login: dict, form: dict) -> None:
        record = self.own(sid, login)
        if not record or form.get("suite") not in (self.hub.layer_of(record).get("follow_ups") or {}) or self.hub.refusal(record, login["user"]):
            return self.send(403, "session ou suite introuvable\n".encode())
        op, _ = self.hub.follow_later(record, form["suite"], self.title_of(record, login) or record["mission"], form.get("demande", ""))
        self.redirect(f"/operations/{op.id}")

    def ephemeral_record(self, sid: str, login: dict) -> dict | None:
        """Session éphémère de l'utilisateur, tant que le hub peut créer des missions ; None sinon."""
        record = self.own(sid, login)
        return record if record and record.get("ephemeral") and creation.enabled(self.hub.config) else None

    def keep_page(self, sid: str, login_id: str, login: dict) -> None:
        """Mission éphémère à enregistrer dans GitLab : nom, groupe et description du projet."""
        record = self.ephemeral_record(sid, login)
        if not record:
            return self.fail("Session introuvable", "Cette session n'existe plus, n'est pas la vôtre ou est déjà dans GitLab.", 404)
        info = record["ephemeral"]
        options = "".join(f'<option value="{html.escape(g)}"{" selected" if g == info["group"] else ""}>{html.escape(g)}</option>'
                          for g in creation.groups_for(self.hub.config, login["user"]))
        self.html("Enregistrer dans GitLab", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Enregistrer dans GitLab</h1></div>
<form method="post" action="/sessions/{sid}/gitlab" class="wizard-form">
{self.csrf_field(login_id)}
<p>Un projet privé est créé et votre travail y est envoyé, avec son historique. La mission n’est plus éphémère : elle n’est
plus supprimée après quelques jours, et l’équipe du groupe peut la voir.</p>
<fieldset class="fields"><legend>Projet GitLab</legend>
<label for="titre">Nom de la mission</label><input id="titre" name="titre" required minlength="3" maxlength="80" value="{html.escape(info["title"])}">
<label for="groupe">Groupe GitLab</label><select id="groupe" name="groupe">{options}</select>
<label for="description">Description (facultative)</label><textarea id="description" name="description" maxlength="500" rows="3"></textarea></fieldset>
<p class="muted small">La session redémarre à la fin, en une minute environ. La conversation et les fichiers sont gardés.</p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary">Enregistrer dans GitLab</button></div>
</form></main>""", bar=self.bar(login_id, login))

    def keep_mission(self, sid: str, login: dict, form: dict) -> None:
        record = self.ephemeral_record(sid, login)
        if not record:
            return self.send(403, "session introuvable\n".encode())
        op, _ = self.hub.adopt_later(record, form.get("groupe", ""), form.get("titre", ""), form.get("description", ""))
        self.redirect(f"/operations/{op.id}")
