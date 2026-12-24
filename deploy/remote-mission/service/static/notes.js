// Onglet « Notes » de la page des fichiers : notes de la mission rangées par type, et recherche dans leur texte.
// La porte lit et classe (lib/vault_notes.py) ; tout est posé en texte, les mots trouvés en morceaux [texte, trouvé].
window.myskillsNotes = function (page) {
  "use strict";
  var WAIT = 250, el = page.el, timer = 0, asked = 0, opened = {}, marked = "";

  function get(path) {
    return fetch(page.api + path, {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { if (!r.ok) throw new Error("code " + r.status); return r.json(); });
  }

  function say(text) { page.state.textContent = text; page.state.hidden = !text; }

  function pieces(tag, parts) {
    var node = el(tag);
    parts.forEach(function (p) { node.appendChild(p[1] ? el("mark", null, p[0]) : document.createTextNode(p[0])); });
    return node;
  }

  function groups(data) {
    var list = el("ul");
    data.groups.forEach(function (g) {
      var li = el("li"), det = el("details"), head = el("summary", null, g.label), ul = el("ul");
      head.append(" ", el("span", {class: "count"}, String(g.notes.length)));
      det.open = !!opened[g.type];
      det.addEventListener("toggle", function () { opened[g.type] = det.open; });
      g.notes.forEach(function (n) { var item = el("li"); item.appendChild(page.link(n.p, n.title)); ul.appendChild(item); });
      det.append(head, ul); li.appendChild(det); list.appendChild(li);
    });
    say("");
    page.panel.replaceChildren(data.groups.length ? list : el("p", {class: "muted pad"}, "Aucune note dans la mission pour l’instant."));
  }

  function results(data) {
    var list = el("ul", {class: "found"}), count = data.results.length + data.more;
    data.results.forEach(function (r) {
      var li = el("li"), a = page.link(r.p, "");
      a.replaceChildren(pieces("b", r.title), el("small", null, r.label), pieces("small", r.excerpt));
      li.appendChild(a); list.appendChild(li);
    });
    say((count ? count + (count > 1 ? " notes trouvées" : " note trouvée") + (data.more ? ", les " + data.results.length + " premières affichées" : "")
      : "Aucune note ne contient tous ces mots") + (data.partial ? " (mission trop grosse : recherche partielle)" : "") + ".");
    page.panel.replaceChildren(list);
  }

  function refresh() {  // réponse d'une demande dépassée ignorée
    var turn = ++asked, query = page.field.value.trim(), searching = query.length > 1;
    return get(searching ? "cherche?q=" + encodeURIComponent(query) : "notes").then(function (data) {
      if (turn !== asked) return;
      (searching ? results : groups)(data);
      mark(marked);
    }).catch(function (e) {
      if (turn === asked) { say(""); page.panel.replaceChildren(el("p", {class: "muted pad"}, "Notes illisibles (" + e.message + ").")); }
    });
  }

  function mark(path) {
    marked = path;
    page.panel.querySelectorAll("a").forEach(function (a) {
      if (a.getAttribute("href") === "#f=" + encodeURIComponent(path)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
  }

  return {refresh: refresh, mark: mark, typed: function () { clearTimeout(timer); timer = setTimeout(refresh, WAIT); }};
};
