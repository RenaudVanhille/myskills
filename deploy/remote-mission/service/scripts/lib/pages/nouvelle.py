"""Nouvelle mission : formulaire, choix de la couche de travail, création dans GitLab ou mission éphémère."""

import html

import access
import couches
import creation
import fichiers
from hub_pages import card, csrf_field, icon, tip
from pages.commun import Page, audit
from pages.sorties import picked

DOCUMENTS_MAX = 20  # documents joints à la création d'une mission


def joined(form: dict) -> int:
    """Nombre de documents joints à la création, envoyés ensuite un à un."""
    value = form.get("documents", "")
    return min(int(value), DOCUMENTS_MAX) if value.isascii() and value.isdigit() else 0


class Nouvelle(Page):
    def new_mission(self, login_id: str, login: dict, values: dict | None = None, problem: str = "",
                    code: int = 200) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        groups = creation.groups_for(self.hub.config, login["user"])
        if not groups:
            need = access.LEVELS.get(self.hub.config["creation"].get("level", 30))
            return self.fail("Nouvelle mission", f"Créer une mission demande le rôle {need} sur un groupe des missions dans GitLab.", 403)
        if problem and self.scripted():
            return self.json(code, {"error": problem})
        values = values or {}
        csrf = self.csrf(login_id)
        options = "".join(f'<option value="{html.escape(g)}"{" selected" if values.get("groupe") == g else ""}>{html.escape(g)}</option>'
                          for g in groups)
        groups_of = creation.choices(self.hub.config)
        natures, chosen = self.catalogue(groups_of, values.get("nature"))
        exits = self.exit_fields(values.get("exits") or [], bare=True)
        keep = ""
        if creation.ephemeral_enabled(self.hub.config) and self.hub.backend.can_ephemeral:
            days = f"{creation.ephemeral_days(self.hub.config):g}"
            rows = (("0", "Dans GitLab", "Un projet privé est créé. Votre travail y est envoyé et l’équipe peut le suivre."),
                    ("1", "Mission éphémère", "Rien ne va dans GitLab. Vous téléchargez le projet en zip ; sans visite pendant "
                     f"{days} jours, il est supprimé définitivement. Sans relecteur ni travail à plusieurs."))
            boxes = "".join(f'<label class="check"><input type="radio" name="ephemere" value="{value}"'
                            f'{" checked" if (value == "1") == bool(values.get("ephemere")) else ""}><span><b>{label}</b><br>'
                            f'<span class="muted small">{text}</span></span></label>' for value, label, text in rows)
            keep = f'<div class="exits keep" role="radiogroup" aria-labelledby="garder"><b id="garder">Où garder le travail ?</b>{boxes}</div>'
        paces = self.pace_fields(values, chosen)
        documents = f"""<div class="documents" data-documents-zone data-keep="espace" hidden><input type="hidden" name="documents" value="0">
<label for="documents">Documents de départ (facultatif)</label><input type="file" id="documents" multiple data-documents data-max="{DOCUMENTS_MAX}" accept="{",".join(sorted(fichiers.UPLOADS))}">
<span class="muted small">Cahier des charges, comptes rendus, schémas... Ils sont déposés dans votre espace, et l’agent commence par eux.</span>
<ul data-documents-list></ul></div>"""
        labels = ["Type de mission", "Nom et description"] + (["Sorties"] if exits else []) + ["Récapitulatif"]
        stepper = '<span class="bar2"></span>'.join(f'<span class="st" data-st="{i}"><b>{i}</b>{t}</span>'
                                                    for i, t in enumerate(labels, 1))
        alert = f'<p class="alert" role="alert">{html.escape(problem)}</p>' if problem else ""
        exits_step = f'<fieldset class="fields" data-step="3"><legend>Sorties autorisées</legend>{exits}</fieldset>' if exits else ""
        self.html("Nouvelle mission", f"""<main class="wizard"><div><a class="muted small" href="/">← Retour aux missions</a>
<h1>Nouvelle mission</h1></div>{alert}
<nav class="stepper" aria-label="Étapes de la création">{stepper}</nav>
<form method="post" action="/missions" id="nouvelle" class="wizard-form" data-wizard>
{csrf_field(csrf)}
<fieldset class="fields" data-step="1"><legend>Que voulez-vous faire ?</legend>{natures}</fieldset>
<fieldset class="fields" data-step="2"><legend>Nom et description</legend>
<label for="titre">Nom de la mission</label><input id="titre" name="titre" required minlength="3" maxlength="80" value="{html.escape(values.get("titre", ""))}"
 placeholder="Ex. Portail sinistres">
<label for="groupe">Groupe GitLab {tip("Le groupe où le projet de la mission est créé. Ses membres pourront voir la mission ; vous en serez mainteneur.")}</label>
<select id="groupe" name="groupe">{options}</select>
<label for="description">Description (facultative)</label><textarea id="description" name="description" maxlength="500" rows="3"
 placeholder="En une phrase : le client, le besoin, l’échéance">{html.escape(values.get("description", ""))}</textarea>{paces}{documents}{keep}</fieldset>
{exits_step}
<fieldset class="fields" data-step="{len(labels)}"><legend>Récapitulatif</legend>
<dl class="recap" data-recap><dt>Type</dt><dd data-of="nature">—</dd>{"".join(f'<dt data-pace="{html.escape(natures_of)}">Rythme</dt><dd data-pace="{html.escape(natures_of)}" data-of="{name}">—</dd>' for name, natures_of in self.pace_groups())}<dt>Nom</dt><dd data-of="titre">—</dd><dt>Groupe</dt><dd data-of="groupe">—</dd>{'<dt>Travail gardé</dt><dd data-of="ephemere">—</dd>' if keep else ""}<dt data-keep="espace">Documents</dt><dd data-keep="espace" data-documents-recap>Aucun</dd></dl>
{'<p class="muted small" data-keep="ephemere">Aucun projet n’est créé dans GitLab. Votre espace de travail s’ouvre en une minute environ.</p>' if keep else ""}
<p class="muted small" data-keep="gitlab">Le projet est créé privé dans GitLab, avec le squelette de la mission ; vous en êtes Maintainer. Les autres membres s’ajoutent dans GitLab.
<span data-where="hub">Votre espace de travail s’ouvre ensuite, en une minute environ.</span>
<span data-where="local">Ce parcours lit du code : la mission se mène ensuite sur votre poste, le hub n’ouvre pas d’espace de travail.</span></p>
<div class="end"><a class="btn" href="/">Annuler</a><button class="btn primary" data-label-local="Créer le projet pour mon poste">Créer et ouvrir</button></div></fieldset>
<div class="nav"><button class="btn" type="button" data-prev>Retour</button><button class="btn primary" type="button" data-next>Continuer{icon("arrow")}</button></div>
</form></main>""", code, more=("documents.js",))

    def pace_groups(self) -> list[tuple[str, str]]:
        """Couches qui demandent un rythme : (nom du champ, natures « couche/nature » séparées par des espaces)."""
        return [(f"rythme-{name}", " ".join(f"{name}/{n}" for n in layer["paces"]["natures"]))
                for name, layer in self.hub.layers.items() if layer.get("paces")]

    def pace_fields(self, values: dict, chosen: str) -> str:
        """Rythme de l'agent (pas à pas, semi-automatique, automatique), montré pour les natures qui le proposent."""
        out = ""
        for name, natures in self.pace_groups():
            layer = self.hub.layers[name.removeprefix("rythme-")]
            choices = layer["paces"]["choices"]
            wanted = values.get("rythme") if values.get("rythme") in choices else next(iter(choices))
            boxes = "".join(f'<label class="check"><input type="radio" name="{name}" value="{key}"{" checked" if key == wanted else ""}>'
                            f'<span><b>{html.escape(c["label"])}</b><br><span class="muted small">{html.escape(c["description"])}</span>'
                            "</span></label>" for key, c in choices.items())
            labels = ", ".join(layer["natures"][n] for n in layer["paces"]["natures"])
            out += (f'<div class="exits" role="radiogroup" aria-labelledby="{name}" data-pace="{html.escape(natures)}">'
                    f'<b id="{name}">Comment l’agent avance-t-il ?</b><br><span class="muted small">{html.escape(labels)}. '
                    f'Vous pourrez changer d’avis en le lui demandant.</span>{boxes}</div>')
        return out

    def pace(self, form: dict) -> str:
        """Rythme demandé pour la nature choisie, vide s'il n'y en a pas."""
        layer, _, nature = form.get("nature", "").rpartition("/")
        layer = layer or couches.default(self.hub.config)
        return couches.pace_of(self.hub.layers.get(layer, {}), nature, form.get(f"rythme-{layer}", ""))

    def created_for_local(self, path: str, title: str) -> None:
        """Projet d'une mission à mener en local : lien GitLab, commande de clonage et marche à suivre."""
        web = f"{self.hub.gitlab}/{path}"
        steps = "".join(f"<li>{t}</li>" for t in (
            f"Récupérez le projet : <code>git clone {html.escape(web)}.git</code>",
            "Mettez le code à étudier dans son dossier <code>code/</code> (ou <code>infra/</code> pour l’infrastructure).",
            "Ouvrez le dossier avec votre agent (Claude Code, Copilot, OpenCode...) et demandez-lui de démarrer la mission.",
            "Poussez votre travail sur une branche : l’équipe le relit dans GitLab."))
        self.html("Projet créé", card(f"{html.escape(title)} : projet créé",
                                      '<p class="muted">Ce parcours lit du code : il se mène sur votre poste, pas dans un espace de '
                                      f'travail du hub.</p><ol class="small">{steps}</ol>',
                                      f'<a class="btn" href="/">Retour aux missions</a><a class="btn primary" href="{html.escape(web)}" '
                                      f'target="_blank" rel="noopener noreferrer">Ouvrir dans GitLab{icon("arrow")}</a>'))

    def where(self, value: str) -> str:
        """Où se mène une nature (« couche/nature ») : hub (session) ou local (le hub crée seulement le projet)."""
        layer, _, key = value.rpartition("/")
        return couches.where(self.hub.layers.get(layer or couches.default(self.hub.config), {}), key)

    def catalogue(self, groups_of: list, wanted: str | None) -> tuple[str, str]:
        """Catalogue des natures de toutes les couches : cartes à lancer dans le hub (recherche et filtres par famille),
        cartes à mener sur son poste (elles lisent du code), suites d'une mission existante (information seule)."""
        default = couches.default(self.hub.config)
        here, away, families = [], [], []
        values = [v for _, _, items in groups_of for v, _ in items]
        chosen = wanted if wanted in values else next((v for v in values if self.where(v) == "hub"), values[0])
        for name, title, items in groups_of:
            cards = self.hub.layers.get(name, {}).get("nature_cards") or {}
            for value, label in items:
                info = cards.get(value.rpartition("/")[2], {})
                family = info.get("family") or title
                if family not in families and info.get("where") != "local":
                    families.append(family)
                badge = (f'<span class="bmad">{html.escape(title)}</span>' if name != default
                         else f'<span class="fam">{html.escape(family)}</span>')
                local = info.get("where") == "local"
                if local:
                    badge = f'<span class="lockt">{icon("lock", 12)}Demande le code</span>'
                chips = "".join(f'<span class="chip2">{html.escape(info[k])}</span>' for k in ("steps", "deliverables") if info.get(k))
                text = f'<span class="muted small">{html.escape(info["description"])}</span>' if info.get("description") else ""
                how = ('<details class="why"><summary>Comment le mener en local ?</summary><span class="muted">Ce parcours lit le '
                       'code du projet ; un espace de travail du hub ne voit que le dépôt de la mission.</span><ol>'
                       '<li>Choisissez-le ici : le hub crée le projet dans GitLab, prêt à l’emploi.</li>'
                       '<li>Récupérez le projet sur votre poste avec votre code, puis ouvrez-le avec votre agent '
                       '(Claude Code, Copilot, OpenCode...).</li><li>Demandez à l’agent de démarrer : il suit les mêmes étapes.</li>'
                       '</ol></details>') if local else ""
                search = html.escape(f"{label} {family} {info.get('description', '')} {info.get('deliverables', '')}".lower())
                card = (f'<label class="nat{" off" if local else ""}" data-family="{html.escape(family)}" data-text="{search}">'
                        f'<input type="radio" name="nature" value="{html.escape(value)}" required data-where="{"local" if local else "hub"}"'
                        f'{" checked" if value == chosen else ""}><span class="top2"><span class="ico">{icon(info.get("icon", "layers"), 22)}</span>'
                        f'{badge}</span><b>{html.escape(label)}</b>{text}{f"<span class=meta2>{chips}</span>" if chips else ""}{how}</label>')
                (away if local else here).append(card)
        chips = "".join(f'<button type="button" class="chip" data-filter="{html.escape(f)}" aria-pressed="false">{html.escape(f)}</button>'
                        for f in families)
        tools = (f'<div class="bar3" data-catalog-tools><div class="find">{icon("search", 18)}<label class="sr" for="cherche">'
                 'Rechercher un parcours</label><input id="cherche" type="search" placeholder="Rechercher : appel d’offres, cloud, RGPD..."'
                 ' data-catalog-search></div><div class="chips" role="group" aria-label="Familles">'
                 f'<button type="button" class="chip" data-filter="" aria-pressed="true">Toutes</button>{chips}</div></div>'
                 if len(here) > 4 else "")
        out = (f'<p class="muted">{len(here)} parcours se lancent ici. L’agent suit leurs étapes, et vous pourrez en sauter.</p>'
               f'{tools}<div class="natures" data-catalog>{"".join(here)}</div>'
               '<p class="muted small" data-catalog-empty hidden>Aucun parcours ne correspond à votre recherche.</p>')
        if away:
            out += (f'<section class="local" aria-labelledby="poste"><h3 id="poste">{icon("laptop")} À mener sur votre poste '
                    f'<span class="count">{len(away)}</span></h3><p class="muted small">Ces parcours lisent le code d’une application. '
                    'Le hub crée leur projet ; le travail se fait ensuite en local.</p>'
                    f'<div class="natures">{"".join(away)}</div></section>')
        follow = {k: v for name in self.hub.layers for k, v in (self.hub.layers[name].get("follow_ups") or {}).items()}
        if follow:
            rows = "".join(f'<div class="it"><span class="ico">{icon(v.get("icon", "layers"), 20)}</span><div><b>{html.escape(v["label"])}</b>'
                           f'<div class="muted small">{html.escape(v["description"])}</div></div></div>' for v in follow.values())
            out += ('<section class="suites" aria-labelledby="suites"><h3 id="suites">Suites d’une mission existante</h3>'
                    '<p class="muted small">Elles reprennent une mission aux étapes validées : lancez-les depuis le menu '
                    f'« … » de sa carte.</p><div class="suite">{rows}</div></section>')
        return out, chosen

    def create_mission(self, login_id: str, login: dict, form: dict) -> None:
        if not creation.enabled(self.hub.config):
            return self.send(404, "inconnu\n".encode())
        values = {k: form.get(k, "") for k in ("titre", "groupe", "nature", "description")}
        values["rythme"] = self.pace(form)
        values["exits"] = picked(self.hub.config, form)
        values["ephemere"] = form.get("ephemere") == "1"
        values["documents"] = joined(form) if self.scripted() else 0
        if values["ephemere"]:
            return self.create_ephemeral(login_id, login, values)
        try:
            path = creation.create(self.hub.config, login["user"], values["groupe"], values["titre"], values["nature"],
                                   values["description"], values["exits"])
        except (OSError, ValueError, KeyError) as error:  # imprévu : page d'erreur plutôt que connexion coupée
            audit("creation_echec", user=login["user"], groupe=values["groupe"][:100], erreur=repr(error)[:200])
            return self.new_mission(login_id, login, values, f"Mission non créée : erreur inattendue ({type(error).__name__}). "
                                    "Réessayez ; si elle revient, transmettez-la à l’administrateur des missions.", 500)
        except creation.CreationError as error:
            audit("creation_refusee", user=login["user"], groupe=values["groupe"][:100], erreur=str(error)[:200])
            return self.new_mission(login_id, login, values, f"Mission non créée : {error}", 400)
        audit("mission_creee", user=login["user"], mission=path, nature=values["nature"], sorties=values["exits"])
        self.hub.forget_missions(login["user"])
        if self.where(values["nature"]) == "local":  # parcours qui lit du code : projet créé, mission menée sur le poste
            return self.created_for_local(path, values["titre"].strip())
        self.open_session(path, login, kickoff={"title": values["titre"].strip(), "nature": values["nature"].rpartition("/")[2],
                                                "description": values["description"].strip()[:500],
                                                "project": path, "user": login["user"], "documents": values["documents"],
                                                "pace": values["rythme"]})

    def create_ephemeral(self, login_id: str, login: dict, values: dict) -> None:
        """Mission éphémère : aucun projet GitLab ; la session s'ouvre sur un squelette neuf, à télécharger en zip."""
        try:
            if not (creation.ephemeral_enabled(self.hub.config) and self.hub.backend.can_ephemeral):
                raise creation.CreationError("missions éphémères non ouvertes sur ce hub")
            mission, layer, info = creation.ephemeral_mission(self.hub.config, login["user"], values["groupe"], values["titre"],
                                                              values["nature"], values["exits"])
        except creation.CreationError as error:
            audit("creation_refusee", user=login["user"], groupe=values["groupe"][:100], erreur=str(error)[:200], ephemere=True)
            return self.new_mission(login_id, login, values, f"Mission non créée : {error}", 400)
        op, _ = self.hub.open_later(mission, login["user"], layer, {
            "title": info["title"], "nature": info["nature"], "description": values["description"].strip()[:500],
            "user": login["user"], "ephemeral": True, "documents": values["documents"],
            "pace": values["rythme"]}, ephemeral=info)
        audit("mission_ephemere", user=login["user"], mission=mission, groupe=info["group"], nature=info["nature"])
        self.redirect(f"/operations/{op.id}")
