// Pages du hub : notifications, boutons occupés, menus, visite guidée (Driver.js) à la première venue.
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

  function ready() {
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
