// Documents joints à la création d'une mission : gardés par le navigateur pendant la création de l'espace, puis
// envoyés un à un à la session par le hub, qui les relaie en flux sans les garder. L'agent démarre à l'entrée,
// quand ils sont là. Sans script, le champ n'apparaît pas et la création reste la même.
(function () {
  "use strict";
  var FIRST = 2000, PATIENCE = 15 * 60 * 1000;

  function el(name, attrs, text) {
    var node = document.createElement(name);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    if (text) node.textContent = text;
    return node;
  }
  function size(bytes) {
    return bytes < 1048576 ? Math.max(1, Math.round(bytes / 1024)) + " Ko" : (bytes / 1048576).toFixed(1).replace(".", ",") + " Mo";
  }
  function wait(ms) { return new Promise(function (done) { setTimeout(done, ms); }); }
  function json(response) {
    return response.json().catch(function () { return {}; }).then(function (data) {
      if (response.ok) return data;
      throw new Error(data.error || "le hub répond avec le code " + response.status);
    });
  }
  function get(url) { return fetch(url, {headers: {Accept: "application/json"}, cache: "no-store"}).then(json); }

  function attach(form) {
    var input = form.querySelector("input[type=file][data-documents]");
    if (!input) return;
    var max = Number(input.getAttribute("data-max")) || 20, list = form.querySelector("[data-documents-list]");
    var count = form.querySelector("input[name=documents]"), recap = form.querySelector("[data-documents-recap]");
    var chosen = [];
    input.closest("[data-documents-zone]").hidden = false;

    function show() {
      list.textContent = "";
      chosen.forEach(function (file, index) {
        var row = el("li"), drop = el("button", {type: "button", class: "btn small", "aria-label": "Retirer " + file.name}, "Retirer");
        drop.addEventListener("click", function () { chosen.splice(index, 1); show(); });
        row.append(el("span", {}, file.name + " (" + size(file.size) + ")"), drop);
        list.appendChild(row);
      });
      count.value = String(chosen.length);
      if (recap) recap.textContent = chosen.length ? chosen.map(function (f) { return f.name; }).join(", ") : "Aucun";
      input.setCustomValidity(chosen.length > max ? max + " documents au plus : déposez les autres dans la session." : "");
    }
    input.addEventListener("change", function () {
      Array.prototype.forEach.call(input.files, function (file) { chosen.push(file); });
      input.value = "";  // la même liste peut être complétée en plusieurs fois
      show();
      input.reportValidity();
    });
    show();
    form.addEventListener("submit", function (event) {
      if (event.defaultPrevented || !chosen.length || form.classList.contains("local-pick")) return;
      event.preventDefault();
      create(form, chosen.slice());
    });
  }

  function create(form, files) {
    var main = form.closest("main"), body = new URLSearchParams(new FormData(form));
    var panel = el("section", {class: "card sending", "aria-live": "polite"});
    var title = el("h1", {}, "Création de votre mission"), step = el("p", {class: "muted"}, "Création de l’espace de travail…");
    var keep = el("p", {class: "muted small"}, "Gardez cette page ouverte jusqu’à la fin de l’envoi.");
    var rows = el("ul", {class: "sending-list"}), end = el("div", {class: "actions"});
    var marks = files.map(function (file) {
      var row = el("li"), state = el("span", {class: "muted small"}, "En attente");
      row.append(el("span", {}, file.name), state);
      rows.appendChild(row);
      return state;
    });
    panel.append(title, step, keep, rows, end);
    main.hidden = true;
    main.after(panel);
    function leaving(event) { event.preventDefault(); }
    window.addEventListener("beforeunload", leaving);
    var sid = "", failed = 0, csrf = body.get("csrf");

    fetch(form.action, {method: "POST", body: body, headers: {"X-Myskills-Creation": "1", Accept: "application/json"}})
      .then(json).then(function (data) { return opened(data.location); })
      .then(function (found) { sid = found; step.textContent = "Démarrage de l’espace de travail (une minute environ)…"; return started(sid, step); })
      .then(function () {
        step.textContent = "Envoi des documents…";
        return files.reduce(function (chain, file, index) {
          return chain.then(function () { return send(sid, csrf, file, marks[index]); })
            .then(function (ok) { if (!ok) failed++; });
        }, Promise.resolve());
      })
      .then(function () {
        window.removeEventListener("beforeunload", leaving);
        if (!failed) { location.assign("/entrer/" + sid); return; }
        title.textContent = "Mission créée";
        keep.remove();
        step.textContent = failed > 1 ? failed + " documents n’ont pas été envoyés : vous pourrez les déposer dans la session." : "Un document n’a pas été envoyé : vous pourrez le déposer dans la session.";
        end.appendChild(el("a", {class: "btn primary", href: "/entrer/" + sid}, "Entrer dans la session"));
      })
      .catch(function (error) {
        window.removeEventListener("beforeunload", leaving);
        keep.remove();
        title.textContent = sid ? "Documents non envoyés" : "Mission non créée";
        step.textContent = error.message;
        step.className = "alert";
        if (sid) { end.appendChild(el("a", {class: "btn primary", href: "/entrer/" + sid}, "Entrer dans la session")); return; }
        var back = el("button", {type: "button", class: "btn primary"}, "Revenir au formulaire");
        back.addEventListener("click", function () {
          panel.remove(); main.hidden = false;
          form.querySelectorAll("button.busy").forEach(function (b) { b.disabled = false; b.classList.remove("busy"); b.removeAttribute("aria-busy"); });
        });
        end.append(back, el("a", {class: "btn", href: "/"}, "Retour aux missions"));
      });
  }
  function opened(url) {  // ouverture de la session suivie jusqu'à son identifiant
    return get(url + "/json").then(function (data) {
      if (data.sid) return data.sid;
      if (data.error) throw new Error(data.error);
      return wait(FIRST / 2).then(function () { return opened(url); });
    });
  }
  function started(sid, step, since) {
    since = since || Date.now();
    return get("/sessions/" + sid + "/documents").then(function (data) {
      if (data.ready) return;
      if (data.problem) step.textContent = data.problem;
      if (Date.now() - since > PATIENCE) throw new Error("L’espace de travail n’a pas démarré à temps. Entrez dans la session plus tard et déposez vos documents.");
      return wait(FIRST).then(function () { return started(sid, step, since); });
    });
  }
  function send(sid, csrf, file, mark) {
    return new Promise(function (done) {
      var xhr = new XMLHttpRequest();
      function over(text, ok) { mark.textContent = text; mark.className = "small " + (ok ? "ok" : "err"); done(ok); }
      xhr.open("PUT", "/sessions/" + sid + "/documents?nom=" + encodeURIComponent(file.name));
      xhr.setRequestHeader("X-Myskills-Csrf", csrf);
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.upload.onprogress = function (e) { if (e.lengthComputable) mark.textContent = Math.round(100 * e.loaded / e.total) + " %"; };
      xhr.onload = function () {
        var data = {}; try { data = JSON.parse(xhr.responseText); } catch (e) { /* réponse non JSON */ }
        if (xhr.status === 201) over("Envoyé", true); else over("Refusé : " + (data.error || "code " + xhr.status), false);
      };
      xhr.onerror = function () { over("Échec de l’envoi", false); };
      xhr.send(file);
    });
  }
  // hub.js pose d'abord ses propres écouteurs (étapes du formulaire) : même ordre que les balises de la page.
  function ready() { document.querySelectorAll("form[data-wizard]").forEach(attach); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();
