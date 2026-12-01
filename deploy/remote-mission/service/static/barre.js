// Boutons de myskills ajoutés à OpenCode web par la porte : aperçu des fichiers et dépôt de documents,
// dans un onglet à part (isolés de l'interface d'OpenCode par un shadow DOM).
(function () {
  "use strict";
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
      voir: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
      deposer: '<path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M5 20h14"/>'
    };
    [["voir", "Aperçu", "Voir les fichiers mis en forme (Markdown, schémas Mermaid)", ""],
     ["deposer", "Déposer", "Déposer des documents dans la mission", "#deposer"]].forEach(function (b) {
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
      button.addEventListener("click", function () {
        var tab = window.open("/_myskills/fichiers" + b[3], "myskills-fichiers");
        if (tab) tab.focus();
      });
      bar.appendChild(button);
    });
    root.append(style, bar);
    document.body.appendChild(host);
  }
  if (document.body) mount(); else document.addEventListener("DOMContentLoaded", mount);
})();
