// Dessin des liens d'une note et des cartes Obsidian (.canvas) : boîtes HTML posées en texte sur une couche SVG de liens.
// La porte calcule et borne les données (lib/vault_graphe.py) ; survol ou focus d'une boîte : ses liens ressortent.
window.myskillsGraphe = function (page) {
  "use strict";
  var el = page.el, SVG = "http://www.w3.org/2000/svg", count = 0;

  function get(path) {
    return fetch(page.api + path, {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { return r.json().then(function (data) { if (!r.ok) throw new Error(data.error || "code " + r.status); return data; }); });
  }

  function svg(tag, attrs) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  function anchor(n, side) {
    if (side === "left") return [n.x, n.y + n.h / 2, -1, 0];
    if (side === "right") return [n.x + n.w, n.y + n.h / 2, 1, 0];
    if (side === "top") return [n.x + n.w / 2, n.y, 0, -1];
    return [n.x + n.w / 2, n.y + n.h, 0, 1];
  }

  function curve(a, b, sides) {
    var right = b.x >= a.x + a.w, left = a.x >= b.x + b.w;
    var from = anchor(a, sides[0] || (right ? "right" : left ? "left" : b.y > a.y ? "bottom" : "top"));
    var to = anchor(b, sides[1] || (right ? "left" : left ? "right" : b.y > a.y ? "top" : "bottom"));
    var bend = Math.max(20, Math.min(160, Math.abs(from[2] ? to[0] - from[0] : to[1] - from[1]) / 2));
    return "M" + from[0] + " " + from[1] + "C" + (from[0] + from[2] * bend) + " " + (from[1] + from[3] * bend) + " "
      + (to[0] + to[2] * bend) + " " + (to[1] + to[3] * bend) + " " + to[0] + " " + to[1];
  }

  function draw(data) {
    var stage = el("div", {class: "stage"}), layer = svg("svg", {width: data.width, height: data.height, "aria-hidden": "true"});
    var tip = "pointe-" + (++count), defs = svg("defs", {});
    var arrow = svg("marker", {id: tip, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 9, markerHeight: 9, markerUnits: "userSpaceOnUse", orient: "auto"});
    arrow.appendChild(svg("path", {d: "M0 0L8 4L0 8z"})); defs.appendChild(arrow); layer.appendChild(defs);
    stage.style.width = data.width + "px"; stage.style.height = data.height + "px";
    var lines = data.edges.map(function (e) {
      var path = svg("path", {class: "edge", d: curve(data.nodes[e.from], data.nodes[e.to], e.sides || []), "marker-end": "url(#" + tip + ")"});
      if (e.label) { var title = svg("title", {}); title.textContent = e.label; path.appendChild(title); }
      layer.appendChild(path);
      return path;
    });
    var boxes = data.nodes.map(function (n, i) {
      var box = n.p ? page.link(n.p, "") : el("div");
      box.replaceChildren(el("b", null, n.title));
      if (n.sub) box.appendChild(el("small", null, n.sub));
      box.title = n.title + (n.sub ? "\n" + n.sub : "");
      box.className = "node " + n.kind;
      box.style.left = n.x + "px"; box.style.top = n.y + "px"; box.style.width = n.w + "px"; box.style.height = n.h + "px";
      if (n.color) box.style.setProperty("--kind", n.color);
      var light = function (on) { data.edges.forEach(function (e, k) { if (e.from === i || e.to === i) lines[k].classList.toggle("on", on); }); };
      box.addEventListener("mouseenter", function () { light(true); }); box.addEventListener("mouseleave", function () { light(false); });
      box.addEventListener("focus", function () { light(true); }); box.addEventListener("blur", function () { light(false); });
      return box;
    });
    boxes.filter(function (b, i) { return data.nodes[i].kind === "group"; }).forEach(function (b) { stage.appendChild(b); });
    stage.appendChild(layer);
    boxes.filter(function (b, i) { return data.nodes[i].kind !== "group"; }).forEach(function (b) { stage.appendChild(b); });
    return stage;
  }

  // Liens d'une note : ce qui la cite à gauche, ce qu'elle cite à droite ; un clic ouvre la note et ses propres liens.
  function around(path, box) {
    return get("graphe?f=" + encodeURIComponent(path)).then(function (data) {
      if (!data.before.length && !data.after.length) return;
      var sec = el("section", {class: "around"}), frame = el("div", {class: "graph"});
      box.appendChild(sec);
      sec.append(el("h2", null, "Autour de cette note"), frame);
      var W = 220, H = 50, STEP = 60, wide = Math.max(frame.clientWidth, 3 * W + 100), rows = 0, nodes = [], edges = [];
      var column = function (cards, more, x, before) {
        var list = cards.map(function (c) { return {p: c.p, title: c.title, sub: c.label + (c.relation ? " · " + c.relation : ""), color: c.color, kind: "file"}; });
        if (more) list.push({title: "… et " + more + (more > 1 ? " autres notes" : " autre note"), kind: "text"});
        rows = Math.max(rows, list.length);
        list.forEach(function (n) { n.x = x; n.w = W; n.h = H; n.before = before; });
        return list;
      };
      var left = column(data.before, data.more_before, 0, true), right = column(data.after, data.more_after, wide - W, false);
      var height = Math.max(1, rows) * STEP - (STEP - H);
      [left, right].forEach(function (list) {
        var top = (height - (list.length * STEP - (STEP - H))) / 2;
        list.forEach(function (n, i) { n.y = top + i * STEP; });
      });
      nodes.push({title: data.note.title, sub: data.note.label, color: data.note.color, kind: "file center", x: (wide - W) / 2, y: (height - H) / 2, w: W, h: H});
      left.concat(right).forEach(function (n) {
        nodes.push(n);
        edges.push(n.before ? {from: nodes.length - 1, to: 0} : {from: 0, to: nodes.length - 1});
      });
      frame.appendChild(draw({width: wide, height: height, nodes: nodes, edges: edges}));
    }).catch(function () { /* dessin facultatif : les rétroliens restent */ });
  }

  // Carte Obsidian : lisible à l'ouverture (la largeur entière si elle tient), zoom par boutons, défilement de la zone.
  function canvas(path, view) {
    return get("carte?f=" + encodeURIComponent(path)).then(function (data) {
      var box = el("article", {class: "doc wide"}), frame = el("div", {class: "graph big", tabindex: "0", role: "region", "aria-label": "Carte, à faire défiler"});
      if (!data.nodes.length) { box.appendChild(el("p", {class: "muted"}, "Carte vide.")); view.appendChild(box); return; }
      data.nodes.forEach(function (n) { n.sub = n.kind === "file" ? n.label : ""; });
      var stage = draw(data), bar = el("div", {class: "zoom", role: "group", "aria-label": "Zoom de la carte"}), scale = 1;
      var zoom = function (value) { scale = Math.max(0.1, Math.min(2, value)); stage.style.zoom = scale; };
      var fit = function () { zoom(Math.min(1, (frame.clientWidth - 34) / data.width, (frame.clientHeight - 34) / data.height)); };
      [["−", "Réduire", function () { zoom(scale / 1.25); }], ["+", "Agrandir", function () { zoom(scale * 1.25); }],
       ["Tout voir", "Toute la carte", fit]].forEach(function (b) {
        var button = el("button", {class: "btn small", type: "button", title: b[1]}, b[0]);
        if (b[0].length < 2) button.setAttribute("aria-label", b[1]);
        button.addEventListener("click", b[2]); bar.appendChild(button);
      });
      bar.appendChild(el("span", {class: "muted small"}, "Survolez une note pour suivre ses liens, cliquez pour l’ouvrir."
        + (data.more ? " Carte trop grande : " + data.more + " éléments non affichés." : "")));
      frame.appendChild(stage); box.append(bar, frame); view.appendChild(box);
      zoom(Math.max(0.7, Math.min(1, (frame.clientWidth - 34) / data.width)));
    });
  }

  return {around: around, canvas: canvas};
};
