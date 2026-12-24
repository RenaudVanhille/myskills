// Boutons de myskills ajoutés à OpenCode par la porte (isolés de son interface par un shadow DOM) :
// Relire ouvre les étapes qui attendent une validation, Notes les notes de la mission (types, recherche), Déposer la page de dépôt de documents dans un onglet à part, Photos ses photos d'étape ; Déconnecter demande au hub de
// publier le travail et d'arrêter la session (POST /_hub/quitter), puis ouvre la page de suivi de l'action au hub.
(function () {
  "use strict";
  var ALERTS = "myskills-alertes-v1", EVERY = 20000, CONFIRM = 5000;
  if (window.top !== window || document.getElementById("myskills-barre")) return;
  function mount() {
    var host = document.createElement("div");
    host.id = "myskills-barre";
    host.style.cssText = "position:fixed;top:7px;right:56px;z-index:2147483000";
    var root = host.attachShadow({mode: "closed"});
    var style = document.createElement("style");
    style.textContent = ":host{all:initial}.bar{display:flex;gap:4px;padding:3px;border-radius:10px;background:rgba(127,127,127,.12);"
      + "backdrop-filter:blur(8px);font:500 13px/1 Inter,ui-sans-serif,system-ui,-apple-system,'Segoe UI',sans-serif}"
      + "button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 10px;border-radius:7px;color:inherit}"
      + "button:hover{background:rgba(127,127,127,.18)}button:focus-visible{outline:2px solid #6366F1;outline-offset:1px}"
      + "button.main{background:linear-gradient(135deg,#4F46E5,#7C3AED);color:#fff}button.main:hover{filter:brightness(1.08)}"
      + "@media (prefers-color-scheme:dark){.bar{color:#ECEEF3}}@media (prefers-color-scheme:light){.bar{color:#111827}}"
      + "@media (max-width:640px){.label{display:none}}";
    var bar = document.createElement("div");
    bar.className = "bar";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", "Fichiers de la mission");
    var icons = {
      relire: '<path d="M4 12l5 5L20 6"/>',
      notes: '<path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7"/><path d="M9 15h5"/>',
      quitter: '<path d="M12 3v9"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
      deposer: '<path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M5 20h14"/>',
      photos: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>'
    };
    [["relire", "Relire", "Relire les livrables d’une étape, la valider ou demander une correction", "#relire"],
     ["notes", "Notes", "Parcourir les notes de la mission par type et chercher dans leur texte", "#notes"],
     ["photos", "Photos", "Photos d’étape : prendre une photo de la mission ou revenir à une photo", "#photos"],
     ["deposer", "Déposer", "Déposer des documents dans la mission", "#deposer"],
     ["quitter", "Déconnecter", "Quitter et arrêter la session (travail publié d'abord, sauf mission éphémère ; l'espace est gardé, elle redémarre à l'entrée)", ""]
    ].forEach(function (b) {
      var button = document.createElement("button");
      button.type = "button";
      button.title = b[2];
      if (b[0] === "deposer") button.className = "main";
      button.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        + 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + icons[b[0]] + "</svg>";
      var label = document.createElement("span");
      label.className = "label";
      label.textContent = b[1];
      button.appendChild(label);
      button.addEventListener("click", b[0] === "quitter" ? function () { leave(button, label); } : function () {
        var tab = window.open("/_myskills/fichiers" + b[3], "myskills-fichiers");
        if (tab) tab.focus();
      });
      bar.appendChild(button);
    });
    // Recherche web : bouton présent seulement si elle est ouverte pour la mission.
    fetch("/_myskills/api/recherche?etat=1", {cache: "no-store"}).then(function (r) { return r.json(); }).then(function (data) {
      if (!data.ouverte) return;
      var button = document.createElement("button");
      button.type = "button";
      button.title = "Relire et envoyer la fiche de recherche de progiciels préparée par l’agent";
      button.textContent = "Recherche web";
      button.addEventListener("click", function () {
        var tab = window.open("/_myskills/recherche", "myskills-recherche");
        if (tab) tab.focus();
      });
      bar.prepend(button);
    }).catch(function () {});
    if ("Notification" in window) bar.prepend(alerts());
    root.append(style, bar);
    // Prévenir quand l'agent finit et que l'onglet n'est pas regardé : notification du navigateur, titre de l'onglet marqué.
    function alerts() {
      var button = document.createElement("button"), working = 0, mark = "\u25CF ";
      button.type = "button";
      button.textContent = "Me prévenir";
      function wanted() { try { return localStorage.getItem(ALERTS) === "1" && Notification.permission === "granted"; } catch (e) { return false; } }
      function show() {
        button.setAttribute("aria-pressed", String(wanted()));
        button.style.fontWeight = wanted() ? "700" : "";
        button.textContent = wanted() ? "\u2713 Me prévenir" : "Me prévenir";
        button.title = Notification.permission === "denied" ? "Notifications bloquées par le navigateur : autorisez-les pour ce site"
          : "Notification du navigateur quand l’agent a fini de répondre et que cet onglet n’est pas à l’écran";
      }
      button.addEventListener("click", function () {
        var on = !wanted();
        (on ? Notification.requestPermission() : Promise.resolve("")).then(function (answer) {
          try { localStorage.setItem(ALERTS, on && answer === "granted" ? "1" : "0"); } catch (e) { /* navigation privée */ }
          show();
        });
      });
      document.addEventListener("visibilitychange", function () {
        if (!document.hidden && document.title.indexOf(mark) === 0) document.title = document.title.slice(mark.length);
      });
      function look() {
        if (!wanted()) { setTimeout(look, EVERY); return; }
        fetch("/_hub/activite", {cache: "no-store"}).then(function (r) { if (!r.ok) throw new Error("fermée"); return r.json(); }).then(function (data) {
          if (data.busy) working = 1;
          else if (working === 1) { working = 2; setTimeout(look, CONFIRM); return; }  // entre deux étapes ? relu avant de prévenir
          else if (working === 2) { working = 0; if (document.hidden) finished(data.review); }
          setTimeout(look, EVERY);
        }).catch(function () { setTimeout(look, 3 * EVERY); });
      }
      function finished(review) {
        if (document.title.indexOf(mark) !== 0) document.title = mark + document.title;
        var note = new Notification("L’agent a fini", {tag: "myskills-agent", lang: "fr",
          body: review ? "Une étape attend votre validation." : "Sa réponse est prête dans la conversation."});
        note.onclick = function () { window.focus(); note.close(); };
      }
      show();
      look();
      return button;
    }
    function leave(button, label) {
      if (button.disabled) return;
      button.disabled = true;
      label.textContent = "Arrêt…";
      fetch("/_hub/quitter", {method: "POST", headers: {"X-Myskills-Quitter": "1"}, credentials: "same-origin"})
        .then(function (r) { return r.json().then(function (data) { return {ok: r.ok, data: data}; }); })
        .then(function (r) {
          if (r.ok && r.data.next) { location.href = r.data.next; return; }
          throw new Error(r.data.error || "arrêt impossible");
        })
        .catch(function (error) {
          button.disabled = false;
          label.textContent = "Déconnecter";
          button.title = "Échec : " + error.message;
        });
    }
    document.body.appendChild(host);
  }
  if (document.body) mount(); else document.addEventListener("DOMContentLoaded", mount);
})();
