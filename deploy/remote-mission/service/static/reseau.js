// Vue graphe des notes de la mission, comme dans Obsidian : un point par note, un trait par lien, un clic ouvre la note.
// Données de la porte (lib/vault_graphe.py, network) ; placement par d3-force (static/vendor), dessin sur un canvas.
// La liste de l'onglet « Notes » donne accès aux mêmes notes au clavier et aux lecteurs d'écran.
window.myskillsReseau = function (page) {
  "use strict";
  var WARM = 400, LABEL = 1.3, el = page.el, places = {}, shown = {};

  function plain(text) { return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }

  function open(view, current) {
    return fetch(page.api + "reseau", {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { if (!r.ok) throw new Error("code " + r.status); return r.json(); })
      .then(function (data) { build(view, current, data); })
      .catch(function (e) { view.appendChild(el("p", {class: "notice"}, "Graphe illisible (" + e.message + ").")); });
  }

  function build(view, current, data) {
    var box = el("article", {class: "doc wide"}), bar = el("div", {class: "zoom"}), kinds = el("div", {class: "kinds", role: "group", "aria-label": "Types de notes affichés"});
    var field = el("input", {type: "search", placeholder: "Mettre en évidence", "aria-label": "Mettre des notes en évidence", autocomplete: "off"});
    var whole = el("button", {class: "btn small", type: "button"}, "Tout voir"), count = el("span", {class: "muted small", role: "status"});
    var frame = el("div", {class: "graph big net"}), canvas = el("canvas", {role: "img", "aria-label": "Graphe des notes et de leurs liens ; les mêmes notes sont dans la liste de gauche"});
    bar.append(field, whole, count); frame.appendChild(canvas); box.append(bar, kinds, frame);
    view.appendChild(box);
    if (!data.nodes.length) { box.replaceChildren(el("p", {class: "muted"}, "Aucune note dans la mission pour l’instant.")); return; }

    var ctx = canvas.getContext("2d"), css = getComputedStyle(document.documentElement);
    var color = function (name) { return css.getPropertyValue(name).trim(); };
    var ink = {}, look = function () { ["text", "muted", "accent", "bg"].forEach(function (n) { ink[n] = color("--" + n); }); };
    var nodes = [], links = [], near = {}, view2 = {x: 0, y: 0, k: 1}, moved = false, over = null, held = null, start = null, sim, needle = "", pending = false;
    data.types.forEach(function (t) { if (!(t.label in shown)) shown[t.label] = !t.hidden; });

    data.types.forEach(function (t) {
      var total = data.nodes.filter(function (n) { return data.types[n.type] === t; }).length;
      var chip = el("button", {type: "button", class: "kind-chip", "aria-pressed": String(shown[t.label])}), dot = el("i");
      if (t.color) dot.style.background = t.color;
      chip.append(dot, t.label + " ", el("span", {class: "muted"}, String(total)));
      chip.addEventListener("click", function () {
        shown[t.label] = !shown[t.label]; chip.setAttribute("aria-pressed", String(shown[t.label]));
        moved = false; populate();
      });
      kinds.appendChild(chip);
    });

    function populate() {  // notes des types affichés ; chacune garde sa place d'un affichage à l'autre
      if (sim) sim.stop();
      var kept = {};
      nodes = []; links = []; near = {}; over = null;
      data.nodes.forEach(function (n, i) {
        if (!shown[data.types[n.type].label]) return;
        var old = places[n.p] || {};
        kept[i] = {p: n.p, title: n.title, find: plain(n.title), color: data.types[n.type].color, degree: 0, x: old.x, y: old.y};
        nodes.push(kept[i]);
      });
      data.edges.forEach(function (e) {
        var a = kept[e[0]], b = kept[e[1]];
        if (!a || !b) return;
        a.degree++; b.degree++;
        (near[a.p] = near[a.p] || {})[b.p] = (near[b.p] = near[b.p] || {})[a.p] = true;
        links.push({source: a, target: b});
      });
      nodes.forEach(function (n) { n.r = 4 + 1.6 * Math.sqrt(n.degree); });
      var alone = nodes.filter(function (n) { return !n.degree; }).length;
      count.textContent = nodes.length + (nodes.length > 1 ? " notes, " : " note, ") + links.length + (links.length > 1 ? " liens" : " lien")
        + (alone ? ", " + alone + (alone > 1 ? " notes isolées" : " note isolée") : "") + (data.more ? " (" + data.more + " liens non affichés)" : "") + ".";
      sim = window.d3.forceSimulation(nodes).stop()
        .force("link", window.d3.forceLink(links).distance(nodes.length > 60 ? 70 : 110)).force("charge", window.d3.forceManyBody().strength(nodes.length > 60 ? -160 : -500).distanceMax(500))
        .force("x", window.d3.forceX().strength(0.06)).force("y", window.d3.forceY().strength(0.06));
      var end = performance.now() + WARM;
      while (performance.now() < end && sim.alpha() > sim.alphaMin()) sim.tick();  // presque en place avant le premier dessin
      if (!moved) fit();
      sim.on("tick", function () { if (!canvas.isConnected) { sim.stop(); return; } keep(); if (!moved) fit(); redraw(); });
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) keep(); else sim.restart();
      redraw();
    }

    function keep() { nodes.forEach(function (n) { places[n.p] = {x: n.x, y: n.y}; }); }

    function fit() {
      var w = canvas.clientWidth, h = canvas.clientHeight, x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      nodes.forEach(function (n) { x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x); y1 = Math.max(y1, n.y); });
      if (!nodes.length || !w) return;
      view2.k = Math.min(1.6, (w - 120) / Math.max(1, x1 - x0), (h - 80) / Math.max(1, y1 - y0));
      view2.x = w / 2 - view2.k * (x0 + x1) / 2; view2.y = h / 2 - view2.k * (y0 + y1) / 2;
    }

    function redraw() { if (!pending) { pending = true; requestAnimationFrame(draw); } }

    function draw() {
      pending = false;
      var ratio = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight, k = view2.k;
      if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); }
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0); ctx.clearRect(0, 0, w, h);
      ctx.setTransform(ratio * k, 0, 0, ratio * k, ratio * view2.x, ratio * view2.y);
      var focus = held || over, lit = function (n) {
        return focus ? n === focus || !!(near[focus.p] || {})[n.p] : needle ? n.find.indexOf(needle) >= 0 : true;
      };
      links.forEach(function (l) {
        var on = focus && (l.source === focus || l.target === focus);
        ctx.globalAlpha = on ? 1 : focus || needle ? 0.1 : links.length > 1000 ? 0.15 : 0.35;
        ctx.strokeStyle = on ? ink.accent : ink.muted; ctx.lineWidth = (on ? 2 : 1) / k;
        ctx.beginPath(); ctx.moveTo(l.source.x, l.source.y); ctx.lineTo(l.target.x, l.target.y); ctx.stroke();
      });
      nodes.forEach(function (n) {
        ctx.globalAlpha = lit(n) ? 1 : 0.2; ctx.fillStyle = n.color || ink.muted;
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 2 * Math.PI); ctx.fill();
        if (n.p === current) { ctx.strokeStyle = ink.accent; ctx.lineWidth = 3 / k; ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 4 / k, 0, 2 * Math.PI); ctx.stroke(); }
      });
      ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.font = 12 / k + "px " + getComputedStyle(document.body).fontFamily;
      ctx.lineJoin = "round"; ctx.lineWidth = 3 / k; ctx.strokeStyle = ink.bg; ctx.fillStyle = ink.text;
      var few = nodes.length <= 40, taken = [];
      nodes.slice().sort(function (a, b) { return (b === focus) - (a === focus) || b.degree - a.degree; }).forEach(function (n) {  // les plus liées d'abord, sans recouvrement
        var chosen = (focus || needle) && lit(n);
        if (!(chosen || ((few || k >= LABEL || n.p === current) && !focus && !needle))) return;
        var text = n.title.length > 34 && n !== focus ? n.title.slice(0, 32) + "…" : n.title;
        var half = ctx.measureText(text).width / 2, top = n.y + n.r + 3 / k, spot = [n.x - half, top, n.x + half, top + 14 / k];
        if (taken.some(function (t) { return spot[0] < t[2] && t[0] < spot[2] && spot[1] < t[3] && t[1] < spot[3]; })) return;
        taken.push(spot);
        ctx.globalAlpha = 1; ctx.strokeText(text, n.x, n.y + n.r + 3 / k); ctx.fillText(text, n.x, n.y + n.r + 3 / k);
      });
      ctx.globalAlpha = 1;
    }

    function at(e) {
      var rect = canvas.getBoundingClientRect(), px = e.clientX - rect.left, py = e.clientY - rect.top;
      var x = (px - view2.x) / view2.k, y = (py - view2.y) / view2.k, best = null, far = Infinity;
      nodes.forEach(function (n) { var d = Math.hypot(n.x - x, n.y - y); if (d < n.r + 6 / view2.k && d < far) { best = n; far = d; } });
      return {px: px, py: py, x: x, y: y, node: best};
    }

    function zoom(px, py, factor) {
      var k = Math.max(0.05, Math.min(6, view2.k * factor));
      view2.x = px - (px - view2.x) * k / view2.k; view2.y = py - (py - view2.y) * k / view2.k; view2.k = k;
      moved = true; redraw();
    }

    canvas.addEventListener("wheel", function (e) { e.preventDefault(); var p = at(e); zoom(p.px, p.py, Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015))); }, {passive: false});
    canvas.addEventListener("pointerdown", function (e) {
      if (e.button) return;
      var p = at(e);
      canvas.setPointerCapture(e.pointerId);
      start = {px: p.px, py: p.py, vx: view2.x, vy: view2.y, node: p.node, drag: false};
    });
    canvas.addEventListener("pointermove", function (e) {
      var p = at(e);
      if (!start) { if (p.node !== over) { over = p.node; canvas.style.cursor = over ? "pointer" : ""; redraw(); } return; }
      if (!start.drag && Math.hypot(p.px - start.px, p.py - start.py) < 4) return;
      if (!start.drag) { start.drag = moved = true; held = start.node; if (held) sim.alphaTarget(0.2).restart(); }
      if (held) { held.fx = p.x; held.fy = p.y; }
      else { view2.x = start.vx + p.px - start.px; view2.y = start.vy + p.py - start.py; canvas.style.cursor = "grabbing"; }
      redraw();
    });
    var release = function (e) {
      var was = start;
      start = null; canvas.style.cursor = "";
      if (held) { held.fx = held.fy = null; held = null; sim.alphaTarget(0); }
      if (e.type === "pointerup" && was && was.node && !was.drag) { keep(); sim.stop(); location.hash = "#f=" + encodeURIComponent(was.node.p); }
      redraw();
    };
    canvas.addEventListener("pointerup", release); canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("pointerleave", function () { if (!start && over) { over = null; redraw(); } });
    whole.addEventListener("click", function () { moved = false; fit(); redraw(); });
    field.addEventListener("input", function () { needle = plain(field.value.trim()); redraw(); });
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { look(); redraw(); });
    new ResizeObserver(function () { if (!moved) fit(); redraw(); }).observe(frame);
    look();
    populate();
  }

  return {open: open};
};
