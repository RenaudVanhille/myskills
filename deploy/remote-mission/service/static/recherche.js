// Recherche web de progiciels : fiche affichée telle qu'elle sort, accord de l'utilisateur, suivi de la recherche.
// Tout texte est posé par textContent : la fiche vient de l'agent, la réponse du web.
(function () {
  "use strict";
  var API = "/_myskills/api/recherche", digest = "", $ = function (id) { return document.getElementById(id); };

  function call(method, query) {
    return fetch(API + query, {method: method, headers: {"X-Myskills-Recherche": "1"}, cache: "no-store"})
      .then(function (r) { return r.json().then(function (data) { if (!r.ok) throw new Error(data.error || "code " + r.status); return data; }); });
  }

  function say(text, items, again) {
    $("message").textContent = text;
    $("erreurs").replaceChildren.apply($("erreurs"), (items || []).map(function (item) {
      var li = document.createElement("li"); li.textContent = item; return li;
    }));
    $("relire").hidden = !again;
    $("etat").hidden = !text;
    $("prevenir").hidden = true;
  }

  function show(data) {
    if (data.erreurs) { say("La fiche ne peut pas sortir en l’état. Demandez à l’agent de la reprendre :", data.erreurs, true); return; }
    digest = data.empreinte;
    $("texte").textContent = data.texte;
    $("mots").hidden = !data.mots.length;
    $("mots-texte").textContent = "Ces mots sont aussi dans le nom de la mission : " + data.mots.join(", ") + ". Je confirme qu’ils ne désignent pas le client.";
    $("confirme").checked = false;
    $("envoyer").disabled = data.mots.length > 0 || !data.restantes;
    $("restantes").textContent = "Recherches restantes dans cette session : " + data.restantes + ".";
    $("fiche").hidden = false;
    say("");
  }

  function follow() {
    call("GET", "?etat=1").then(function (data) {
      if (data.etat === "en-cours") { say("Recherche en cours, quelques minutes au plus. Vous pouvez fermer cet onglet."); setTimeout(follow, 3000); return; }
      if (data.etat === "terminee") {
        say(data.candidats + " produit(s) trouvé(s), dans " + data.fichier + ". " + (data.reprise
          ? "L’agent reprend son travail dans la conversation." : "Il travaillait déjà : envoyez-lui ce message quand il a fini."), data.reprise ? [] : [data.phrase], true);
        $("prevenir").hidden = data.reprise;
        return;
      }
      say(data.message || "Aucune recherche en cours.", [], true);
    }).catch(function (e) { say("Suivi impossible (" + e.message + ").", [], true); });
  }

  function load() {
    $("fiche").hidden = true;
    say("Lecture de la fiche…");
    call("GET", "").then(show).catch(function (e) { say(e.message, [], true); });
  }

  $("prevenir").addEventListener("click", function () {
    fetch("/_myskills/api/message", {method: "POST", headers: {"X-Myskills-Message": "1", "Content-Type": "application/json"},
                                     body: JSON.stringify({type: "recherche"})})
      .then(function (r) { return r.json().then(function (data) { if (!r.ok) throw new Error(data.error || "code " + r.status); }); })
      .then(function () { say("Message envoyé : l’agent répond dans la conversation.", [], true); })
      .catch(function (e) { say("Pas encore envoyé : " + e.message + ".", [], true); $("prevenir").hidden = false; });
  });
  $("confirme").addEventListener("change", function () { $("envoyer").disabled = !this.checked; });
  $("relire").addEventListener("click", load);
  $("envoyer").addEventListener("click", function () {
    $("envoyer").disabled = true;
    call("POST", "?h=" + digest + ($("confirme").checked ? "&mots=1" : ""))
      .then(function () { $("fiche").hidden = true; follow(); })
      .catch(function (e) { $("fiche").hidden = true; say(e.message, [], true); });
  });
  call("GET", "?etat=1").then(function (data) { if (data.etat === "en-cours") follow(); else load(); })
    .catch(function (e) { say(e.message, [], true); });
})();
