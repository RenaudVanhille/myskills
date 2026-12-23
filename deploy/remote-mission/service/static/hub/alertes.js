// « Me prévenir » : notification du navigateur quand l'agent d'une de mes sessions finit de répondre, tant qu'un onglet
// du hub reste ouvert. Rien ne sort du navigateur : le hub dit seulement quelles sessions travaillent.
(function () {
  "use strict";
  var CHOICE = "myskills-alertes-v1", EVERY = 20000, CONFIRM = 5000;
  var busy = {}, timer = 0, button = null;

  function wanted() { try { return localStorage.getItem(CHOICE) === "1"; } catch (error) { return false; } }
  function choose(on) { try { localStorage.setItem(CHOICE, on ? "1" : "0"); } catch (error) { /* navigation privée */ } }
  function active() { return wanted() && Notification.permission === "granted"; }
  function show() {
    button.setAttribute("aria-pressed", String(active()));
    button.title = Notification.permission === "denied" ? "Notifications bloquées par le navigateur : autorisez-les pour ce site"
      : active() ? "Vous serez prévenu quand l’agent aura fini, tant que cette page est ouverte" : "Être prévenu quand l’agent a fini de répondre";
  }
  function notify(session) {
    var note = new Notification(session.title, {tag: "myskills-" + session.id, lang: "fr",
      body: session.review ? "L’agent a fini : une étape attend votre validation." : "L’agent a fini de répondre."});
    note.onclick = function () { window.focus(); note.close(); location.assign("/entrer/" + session.id); };
  }
  function look() {
    clearTimeout(timer);
    if (!active()) return;
    fetch("/accueil/activite", {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { if (r.status === 401) { throw new Error("connexion"); } return r.json(); })
      .then(function (data) {
        var sure = true;
        (data.sessions || []).forEach(function (s) {
          if (s.busy) { busy[s.id] = 1; return; }
          if (!busy[s.id]) return;
          if (busy[s.id] === 1) { busy[s.id] = 2; sure = false; return; }  // entre deux étapes ? relu avant de prévenir
          delete busy[s.id];
          if (!s.watched) notify(s);  // onglet de la session ouvert : il prévient lui-même
        });
        timer = setTimeout(look, sure ? EVERY : CONFIRM);
      })
      .catch(function (error) { if (error.message !== "connexion") timer = setTimeout(look, 3 * EVERY); });
  }
  function ready() {
    button = document.getElementById("alertes");
    if (!button || !("Notification" in window)) return;
    button.hidden = false;
    show();
    button.addEventListener("click", function () {
      if (active()) { choose(false); show(); return; }
      Notification.requestPermission().then(function (answer) { choose(answer === "granted"); show(); look(); });
    });
    look();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();
