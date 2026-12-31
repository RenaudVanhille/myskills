// Pages du hub : notifications, boutons occupés, menus, visite guidée (Driver.js) à la première venue,
// assistant de création de mission en étapes (sans script, toutes ses étapes restent visibles).
// Servi par le hub (CSP script-src 'self'), sans eval ni code en ligne. Les actions lourdes passent par htmx
// (attributs hx-* posés par le serveur) ; ce fichier n'appelle jamais le serveur lui-même.
(function () {
  "use strict";
  var VISITE = "myskills-visite-v1";

  // -- notifications -----------------------------------------------------------------------------------------
  function dismiss(item) {
    item.classList.remove("in");
    setTimeout(function () { item.remove(); }, 250);
  }
  function toast(message, kind) {
    var box = document.getElementById("toasts");
    if (!box || !message) return;
    var item = document.createElement("div");
    item.className = "toast " + (kind || "ok");
    item.setAttribute("role", kind === "err" ? "alert" : "status");
    var text = document.createElement("span");
    text.textContent = message;
    var close = document.createElement("button");
    close.type = "button";
    close.className = "toast-x";
    close.setAttribute("aria-label", "Fermer la notification");
    close.textContent = "×";
    close.addEventListener("click", function () { dismiss(item); });
    item.append(text, close);
    box.appendChild(item);
    requestAnimationFrame(function () { item.classList.add("in"); });
    setTimeout(function () { if (item.isConnected) dismiss(item); }, kind === "err" ? 12000 : 6000);
  }
  // En-tête HX-Trigger du hub : {"toast": {"message": "...", "kind": "ok|warn|err"}}
  document.addEventListener("toast", function (event) {
    var detail = event.detail || {};
    toast(detail.message, detail.kind);
  });
  document.addEventListener("htmx:responseError", function (event) {
    var code = event.detail && event.detail.xhr ? event.detail.xhr.status : "?";
    toast("Le hub n’a pas pu traiter la demande (code " + code + "). Rechargez la page.", "err");
  });
  document.addEventListener("htmx:sendError", function () {
    toast("Hub injoignable : vérifiez votre connexion, la page se remettra à jour.", "err");
  });

  // -- boutons occupés (formulaires classiques) ----------------------------------------------------------------
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.hasAttribute("data-wizard") && !wizardDone(form)) { event.preventDefault(); return; }
    if (event.defaultPrevented || form.hasAttribute("hx-post")) return;  // htmx : hx-disabled-elt
    var button = event.submitter || form.querySelector("button");
    if (!button) return;
    setTimeout(function () {  // après l'envoi : le formulaire part avec ses champs
      button.disabled = true;
      button.classList.add("busy");
      button.setAttribute("aria-busy", "true");
    }, 0);
  });
  window.addEventListener("pageshow", function (event) {  // retour arrière : boutons rendus
    if (!event.persisted) return;
    document.querySelectorAll("button.busy").forEach(function (button) {
      button.disabled = false;
      button.classList.remove("busy");
      button.removeAttribute("aria-busy");
    });
  });

  // -- menus déroulants : un seul ouvert, fermés au clic dehors ou par Échap -----------------------------------
  document.addEventListener("click", function (event) {
    document.querySelectorAll("details.pop[open]").forEach(function (menu) {
      if (!menu.contains(event.target)) menu.removeAttribute("open");
    });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    document.querySelectorAll("details.pop[open]").forEach(function (menu) {
      menu.removeAttribute("open");
      var summary = menu.querySelector("summary");
      if (summary) summary.focus();
    });
  });

  // -- visite guidée ---------------------------------------------------------------------------------------------
  function steps() {
    var days = document.body.getAttribute("data-jours") || "21";
    var all = [
      {popover: {title: "Bienvenue dans vos missions",
                 description: "Chaque mission a son espace de travail en ligne, avec un agent qui avance avec vous. " +
                              "Faisons le tour en une minute."}},
      {element: "[data-tour=afaire]", popover: {title: "À faire par vous",
        description: "Les étapes où l’agent attend votre avis. Relisez, validez, et il continue."}},
      {element: "[data-tour=mode]", popover: {title: "Simple ou expert",
        description: "Le mode simple garde l’essentiel. Le mode expert montre aussi les branches GitLab, " +
                     "les demandes de fusion et le coût du modèle."}},
      {element: "[data-tour=recherche]", popover: {title: "Retrouver une mission",
        description: "Cherchez par nom, groupe ou description. Les filtres montrent vos sessions ou celles de l’équipe."}},
      {element: "[data-tour=nouvelle]", popover: {title: "Créer une mission",
        description: "Un projet GitLab prêt à l’emploi, dont vous êtes mainteneur. L’agent démarre la mission avec vous."}},
      {element: "[data-tour=ouvrir]", popover: {title: "Ouvrir une session",
        description: "Une session est votre espace sur la mission : une copie du dépôt et l’agent. " +
                     "Elle démarre en une minute environ ; vous suivez chaque étape."}},
      {element: "[data-tour=entrer]", popover: {title: "Entrer et reprendre",
        description: "La conversation et les fichiers vous attendent là où vous les avez laissés."}},
      {element: "[data-tour=publier]", popover: {title: "Publier sur GitLab",
        description: "Envoie votre travail sur la branche de la session et ouvre une demande de fusion. " +
                     "La carte suit la publication : vous pouvez continuer à naviguer."}},
      {element: "[data-tour=relecteurs]", popover: {title: "Faire relire",
        description: "Invitez un collègue à suivre la conversation et les fichiers, en lecture seule."}},
      {element: "[data-tour=plus]", popover: {title: "Arrêter ou supprimer",
        description: "Arrêter publie puis met la session en veille, l’espace est gardé. Supprimer l’efface. " +
                     "Une session inutilisée " + days + " jours est supprimée : publiez avant."}},
      {element: "#visite", popover: {title: "Revoir la visite",
        description: "Ce bouton relance la visite quand vous voulez. Bonne mission !"}}
    ];
    return all.filter(function (step) { return !step.element || document.querySelector(step.element); });
  }
  function tour() {
    if (!(window.driver && window.driver.js)) return;
    window.driver.js.driver({
      showProgress: true, progressText: "{{current}} sur {{total}}", nextBtnText: "Suivant",
      prevBtnText: "Précédent", doneBtnText: "C’est parti", popoverClass: "visite", steps: steps(),
      onDestroyed: function () { try { localStorage.setItem(VISITE, "1"); } catch (error) { /* navigation privée */ } }
    }).drive();
  }

  // -- assistant de création : une étape à la fois, récapitulatif avant l'envoi ------------------------------------
  function wizardSteps(form) { return Array.prototype.slice.call(form.querySelectorAll("[data-step]")); }
  function wizardAt(form) {
    var steps = wizardSteps(form);
    for (var i = 0; i < steps.length; i++) if (!steps[i].hidden) return i;
    return 0;
  }
  function wizardValid(step) {
    var fields = step.querySelectorAll("input, select, textarea");
    for (var i = 0; i < fields.length; i++) if (!fields[i].checkValidity()) { fields[i].reportValidity(); return false; }
    return true;
  }
  function wizardRecap(form) {
    form.querySelectorAll("[data-of]").forEach(function (cell) {
      var name = cell.getAttribute("data-of"), value = "—";
      var field = form.querySelector("[name=" + name + "]:checked") || form.querySelector("[name=" + name + "]:not([type=radio])");
      if (field && field.type === "radio") {
        var title = field.closest("label") && field.closest("label").querySelector("b");
        value = title ? title.textContent : field.value;
      } else if (field && field.tagName === "SELECT") {
        value = field.options[field.selectedIndex] ? field.options[field.selectedIndex].text : "—";
      } else if (field && field.value.trim()) {
        value = field.value.trim();
      }
      cell.textContent = value;
    });
  }
  function wizardShow(form, index) {
    var steps = wizardSteps(form);
    index = Math.max(0, Math.min(index, steps.length - 1));
    steps.forEach(function (step, i) { step.hidden = i !== index; });
    document.querySelectorAll(".stepper .st").forEach(function (mark, i) {
      mark.classList.toggle("on", i === index);
      mark.classList.toggle("done", i < index);
      if (i === index) mark.setAttribute("aria-current", "step"); else mark.removeAttribute("aria-current");
    });
    var prev = form.querySelector("[data-prev]"), next = form.querySelector("[data-next]");
    if (prev) prev.style.visibility = index === 0 ? "hidden" : "visible";
    if (next) next.style.visibility = index === steps.length - 1 ? "hidden" : "visible";
    if (index === steps.length - 1) wizardRecap(form);
    var focus = steps[index].querySelector("input:not([type=hidden]):not([type=radio]), select, textarea, input:checked");
    if (focus && index > 0) focus.focus();
  }
  function wizardDone(form) {  // envoi seulement depuis la dernière étape ; avant, Entrée passe à la suivante
    var at = wizardAt(form), steps = wizardSteps(form);
    if (at === steps.length - 1) return true;
    if (wizardValid(steps[at])) wizardShow(form, at + 1);
    return false;
  }
  function catalog(form) {  // recherche et filtre par famille des parcours ; parcours en local : bouton et texte adaptés
    var search = form.querySelector("[data-catalog-search]"), family = "";
    var cards = Array.prototype.slice.call(form.querySelectorAll("[data-catalog] .nat"));
    function apply() {
      var words = (search && search.value || "").toLowerCase().trim().split(/\s+/).filter(Boolean), shown = 0;
      cards.forEach(function (card) {
        var text = card.getAttribute("data-text") || "";
        var ok = (!family || card.getAttribute("data-family") === family) &&
                 words.every(function (w) { return text.indexOf(w) !== -1; });
        card.hidden = !ok && !card.querySelector("input:checked");
        if (!card.hidden) shown++;
      });
      var empty = form.querySelector("[data-catalog-empty]");
      if (empty) empty.hidden = shown > 0;
    }
    if (search) search.addEventListener("input", apply);
    form.querySelectorAll("[data-filter]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        family = chip.getAttribute("data-filter");
        form.querySelectorAll("[data-filter]").forEach(function (c) { c.setAttribute("aria-pressed", String(c === chip)); });
        apply();
      });
    });
    var submit = form.querySelector("[data-label-local]"), label = submit ? submit.textContent : "";
    function where() {
      var picked = form.querySelector("input[name=nature]:checked");
      var local = !!picked && picked.getAttribute("data-where") === "local";
      form.classList.toggle("local-pick", local);
      var keep = form.querySelector("input[name=ephemere][value='0']");
      if (local && keep) keep.checked = true;  // parcours mené sur le poste : toujours un projet GitLab
      var gone = form.querySelector("input[name=ephemere]:checked");
      form.classList.toggle("ephemere-pick", !!gone && gone.value === "1");
      form.querySelectorAll("[data-pace]").forEach(function (part) {  // rythme de l'agent : natures qui le proposent
        part.hidden = !picked || part.getAttribute("data-pace").split(" ").indexOf(picked.value) === -1;
      });
      if (submit) submit.textContent = local ? submit.getAttribute("data-label-local") : label;
    }
    form.querySelectorAll("input[name=nature], input[name=ephemere]").forEach(function (radio) { radio.addEventListener("change", where); });
    where();
  }
  function wizard(form) {
    catalog(form);
    var steps = wizardSteps(form);
    var start = 0;  // formulaire renvoyé avec une erreur : on reprend à l'étape du nom
    if (document.querySelector(".wizard .alert")) start = Math.min(1, steps.length - 1);
    form.querySelector("[data-next]").addEventListener("click", function () { wizardDone(form); });
    form.querySelector("[data-prev]").addEventListener("click", function () { wizardShow(form, wizardAt(form) - 1); });
    form.querySelectorAll("input[type=radio]").forEach(function (radio) {
      radio.addEventListener("dblclick", function () { wizardDone(form); });
    });
    wizardShow(form, start);
  }

  function ready() {
    document.documentElement.classList.add("js");
    document.querySelectorAll("form[data-wizard]").forEach(wizard);
    document.querySelectorAll("[data-visite]").forEach(function (button) { button.addEventListener("click", tour); });
    var notices = document.getElementById("avis");
    if (notices) {
      try {
        JSON.parse(notices.getAttribute("data-avis") || "[]").forEach(function (n) { toast(n.message, n.kind); });
      } catch (error) { /* rien à montrer */ }
    }
    var replay = document.getElementById("visite");
    if (replay) replay.addEventListener("click", tour);
    var seen = false;
    try { seen = localStorage.getItem(VISITE) === "1"; } catch (error) { seen = true; }
    if (document.body.getAttribute("data-tour") && !seen) setTimeout(tour, 400);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();
