// Fichiers de la mission : arborescence, aperçu (Markdown, Mermaid, images, PDF, texte) et dépôt de documents.
// Aucun contenu n'est interprété sans DOMPurify ; les schémas Mermaid sont rendus en mode strict.
(function () {
  "use strict";
  var API = "/_myskills/api/";
  var files = [], known = {}, byName = {}, docs = "documents", maxMb = 50, current = "";
  var $ = function (id) { return document.getElementById(id); };
  var raw = function (path) { return API + "fichier?f=" + encodeURIComponent(path); };
  var ext = function (path) { var m = /\.([^./]+)$/.exec(path); return m ? m[1].toLowerCase() : ""; };
  var base = function (path) { return path.split("/").pop(); };
  var dirOf = function (path) { var i = path.lastIndexOf("/"); return i < 0 ? "" : path.slice(0, i); };
  var TEXT = ["txt", "csv", "json", "yaml", "yml", "xml", "drawio", "mmd", "puml", "html", "htm", "css", "js", "py", "sql",
              "tf", "bicep", "sh", "toml", "ini", "base", "canvas", "c4", "dsl"];
  var IMG = ["png", "jpg", "jpeg", "gif", "webp", "svg"], MEDIA = ["mp3", "m4a", "wav", "mp4", "webm"];

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text != null) node.textContent = text;
    return node;
  }

  function load() {
    return fetch(API + "arbre", {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { if (!r.ok) throw new Error("code " + r.status); return r.json(); })
      .then(function (data) {
        files = data.files || []; docs = data.documents || "documents"; maxMb = data.max_mb || 50;
        if (data.mission) { $("mission").textContent = data.mission; document.title = data.mission + " · fichiers"; }
        if (data.lecture) {  // relecteur invité : ni dépôt, ni photo, ni projet complet, retour à la conversation en lecture
          $("ouvrir-depot").hidden = true; $("ouvrir-photos").hidden = true; $("projet").hidden = true; $("exporter").hidden = true; $("lire-conversation").hidden = false;
        }
        if (data.ephemere) {
          document.querySelector(".brand .sub").textContent = "Mission éphémère · rien dans GitLab, téléchargez le projet complet";
        }
        known = {}; byName = {};
        files.forEach(function (f) {
          known[f.p] = f;
          var name = base(f.p).toLowerCase(), stem = name.replace(/\.md$/, "");
          if (!byName[name] || f.p.length < byName[name].length) byName[name] = f.p;
          if (/\.md$/.test(name) && (!byName[stem] || f.p.length < byName[stem].length)) byName[stem] = f.p;
        });
        $("depot-dest").textContent = "Les fichiers vont dans le dossier « " + docs + " » de la mission ; un fichier du même nom n’est jamais remplacé. " + maxMb + " Mo au plus par fichier.";
        tree();
      })
      .catch(function (e) { $("arbre").replaceChildren(el("p", {class: "muted pad"}, "Fichiers illisibles (" + e.message + ").")); });
  }

  function tree() {
    var needle = $("filtre").value.trim().toLowerCase(), root = {dirs: {}, files: []};
    files.forEach(function (f) {
      if (needle && f.p.toLowerCase().indexOf(needle) < 0) return;
      var parts = f.p.split("/"), node = root;
      parts.slice(0, -1).forEach(function (p) { node = node.dirs[p] = node.dirs[p] || {dirs: {}, files: []}; });
      node.files.push(f.p);
    });
    var build = function (node, prefix, depth) {
      var ul = el("ul");
      Object.keys(node.dirs).sort(function (a, b) { return a.localeCompare(b, "fr"); }).forEach(function (name) {
        var path = prefix + name, li = el("li"), det = el("details");
        if (needle || depth < 1 || (current && current.indexOf(path + "/") === 0)) det.open = true;
        det.appendChild(el("summary", null, name));
        det.appendChild(build(node.dirs[name], path + "/", depth + 1));
        li.appendChild(det); ul.appendChild(li);
      });
      node.files.sort(function (a, b) { return base(a).localeCompare(base(b), "fr"); }).forEach(function (path) {
        var li = el("li"), a = el("a", {href: "#f=" + encodeURIComponent(path), title: path});
        if (path === current) a.setAttribute("aria-current", "page");
        a.appendChild(el("span", {class: "ext"}, ext(path).slice(0, 4)));
        a.appendChild(el("span", null, base(path)));
        li.appendChild(a); ul.appendChild(li);
      });
      return ul;
    };
    var list = build(root, "", 0);
    $("arbre").replaceChildren(list.childNodes.length ? list : el("p", {class: "muted pad"}, needle ? "Aucun fichier ne correspond." : "Mission vide."));
  }

  function route() {
    var hash = location.hash;
    if (hash === "#deposer") { openUpload(); return; }
    if (hash === "#photos") { openPhotos(); return; }
    if (hash.indexOf("#f=") === 0) show(decodeURIComponent(hash.slice(3)));
  }

  function header(path) {
    var bar = el("div", {class: "crumbs"});
    bar.appendChild(el("span", {class: "path"}, path));
    var open = el("a", {class: "btn small", href: raw(path), target: "_blank", rel: "noopener"}, "Ouvrir le fichier brut");
    bar.appendChild(open);
    return bar;
  }

  function show(path) {
    current = path; tree();
    var view = $("vue"), kind = ext(path);
    view.replaceChildren(header(path));
    view.scrollTop = 0;
    if (!known[path]) { view.appendChild(el("p", {class: "notice"}, "Fichier introuvable dans la mission.")); return; }
    if (kind === "md") return markdown(path, view);
    if (kind === "base") return bases(path, view);
    if (IMG.indexOf(kind) >= 0) { var box = el("div", {class: "doc"}); box.appendChild(el("img", {class: "media", src: raw(path), alt: base(path)})); view.appendChild(box); return; }
    if (MEDIA.indexOf(kind) >= 0) { view.appendChild(el(/^(mp3|m4a|wav)$/.test(kind) ? "audio" : "video", {class: "media", src: raw(path), controls: ""})); return; }
    if (kind === "pdf") { view.appendChild(el("iframe", {class: "pdf", src: raw(path), title: base(path)})); return; }
    if (TEXT.indexOf(kind) >= 0 || !kind) {
      fetch(raw(path)).then(function (r) { return r.text(); }).then(function (text) {
        var box = el("div", {class: "doc"}), pre = el("pre");
        pre.appendChild(el("code", null, text)); box.appendChild(pre); view.appendChild(box);
      });
      return;
    }
    var info = el("div", {class: "doc"});
    info.appendChild(el("p", null, "Pas d’aperçu pour ce type de fichier."));
    info.appendChild(el("a", {class: "btn", href: raw(path)}, "Télécharger " + base(path)));
    view.appendChild(info);
  }

  function resolve(from, target) {
    target = target.split("#")[0];
    try { target = decodeURIComponent(target); } catch (e) { /* tel quel */ }
    var parts = (target.charAt(0) === "/" ? [] : dirOf(from).split("/")).concat(target.split("/")), out = [];
    parts.forEach(function (p) { if (p === "..") out.pop(); else if (p && p !== ".") out.push(p); });
    var path = out.join("/");
    if (known[path]) return path;
    if (known[path + ".md"]) return path + ".md";
    return byName[base(target).toLowerCase()] || byName[base(target).toLowerCase().replace(/\.md$/, "")] || "";
  }

  function wikilinks(text) {
    return text.replace(/(!?)\[\[([^\]|#\n]+)(#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]/g, function (all, bang, target, anchor, alias) {
      target = target.replace(/\\$/, "");  // [[note\|alias]] dans un tableau Markdown
      var path = byName[target.trim().toLowerCase()] || byName[base(target.trim()).toLowerCase()] || "";
      var label = (alias || target).trim().replace(/[[\]]/g, "");
      if (bang && path && IMG.indexOf(ext(path)) >= 0) return "![" + label + "](<msk:" + path + ">)";
      if (bang && path && ext(path) === "md") return "[↪ " + label + "](<msk:" + path + ">)";
      return path ? "[" + label + "](<msk:" + path + ">)" : "[" + label + "](<msk-absent:" + target.trim() + ">)";
    });
  }

  function frontmatter(text, box) {
    var m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text);
    if (!m) return text;
    var dl = el("dl", {class: "props"}), key = null;
    m[1].split(/\r?\n/).forEach(function (line) {
      var kv = /^([\w.-]+):\s*(.*)$/.exec(line), item = /^\s+-\s*(.*)$/.exec(line);
      if (kv) { key = kv[1]; dl.appendChild(el("dt", null, key)); dl.appendChild(el("dd", null, kv[2].replace(/^["']|["']$/g, ""))); }
      else if (item && key) { var dd = dl.lastChild; dd.textContent += (dd.textContent ? ", " : "") + item[1].replace(/^["']|["']$/g, ""); }
    });
    if (dl.childNodes.length) box.appendChild(dl);
    return text.slice(m[0].length);
  }

  function markdown(path, view) {
    fetch(raw(path)).then(function (r) { return r.text(); }).then(function (text) {
      var box = el("article", {class: "doc"});
      if (!window.marked || !window.DOMPurify) {
        view.appendChild(el("p", {class: "notice"}, "Mise en forme indisponible dans cette session (bibliothèques d’aperçu absentes) : texte brut."));
        var pre = el("pre"); pre.appendChild(el("code", null, text)); box.appendChild(pre); view.appendChild(box); return;
      }
      var body = wikilinks(frontmatter(text, box));
      var html = window.marked.parse(body, {gfm: true, async: false});
      var content = el("div");
      content.innerHTML = window.DOMPurify.sanitize(html, {ALLOWED_URI_REGEXP: /^(?:(?:https?|mailto|msk|msk-absent):|[^a-z]|[a-z+.-]+(?:[^a-z+.\-:]|$))/i});
      box.appendChild(content); view.appendChild(box);
      links(path, content); callouts(content);
      diagrams(content);
      backlinks(path, box);
    });
  }

  // -- vault : rétroliens et tableaux (calculés par la porte, rendus en texte) ---------------------
  function noteLink(path, title) {
    return el("a", {href: "#f=" + encodeURIComponent(path), title: path}, title || base(path));
  }

  function backlinks(path, box) {
    fetch(API + "retroliens?f=" + encodeURIComponent(path), {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { return r.ok ? r.json() : {links: []}; })
      .then(function (data) {
        var items = data.links || [], sec = el("section", {class: "backlinks"});
        sec.appendChild(el("h2", null, "Rétroliens" + (items.length ? " (" + items.length + ")" : "")));
        if (!items.length) sec.appendChild(el("p", {class: "muted small"}, "Aucune note de la mission ne lie celle-ci."));
        var ul = el("ul");
        items.forEach(function (item) { var li = el("li"); li.appendChild(noteLink(item.p, item.title)); ul.appendChild(li); });
        if (items.length) sec.appendChild(ul);
        box.appendChild(sec);
      })
      .catch(function () { /* rétroliens facultatifs */ });
  }

  function bases(path, view) {
    fetch(API + "tableau?f=" + encodeURIComponent(path), {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { return r.json().then(function (data) { if (!r.ok) throw new Error(data.error || "code " + r.status); return data; }); })
      .then(function (data) {
        var box = el("article", {class: "doc"});
        if (!(data.views || []).length) box.appendChild(el("p", {class: "muted"}, "Aucun tableau dans ce fichier."));
        (data.views || []).forEach(function (v) {
          box.appendChild(el("h2", null, v.name + " (" + (v.rows.length + (v.more || 0)) + ")"));
          if (!v.rows.length) { box.appendChild(el("p", {class: "muted small"}, "Aucune note pour l’instant.")); return; }
          var table = el("table"), head = el("tr");
          v.columns.forEach(function (c) { head.appendChild(el("th", null, c)); });
          table.appendChild(head);
          v.rows.forEach(function (row) {
            var tr = el("tr"), first = el("td");
            first.appendChild(noteLink(row.p, row.title)); tr.appendChild(first);
            row.cells.forEach(function (c) { tr.appendChild(el("td", null, c)); });
            table.appendChild(tr);
          });
          box.appendChild(table);
          if (v.more) box.appendChild(el("p", {class: "muted small"}, "… et " + v.more + " autres notes."));
        });
        view.appendChild(box);
      })
      .catch(function (e) {
        view.appendChild(el("p", {class: "notice"}, (e.message || "Tableau illisible") + " : texte du fichier."));
        fetch(raw(path)).then(function (r) { return r.text(); }).then(function (text) {
          var box = el("div", {class: "doc"}), pre = el("pre");
          pre.appendChild(el("code", null, text)); box.appendChild(pre); view.appendChild(box);
        });
      });
  }

  function unescapeUri(text) {  // marked encode les adresses (espaces, accents)
    try { return decodeURIComponent(text); } catch (e) { return text; }
  }

  function links(path, content) {
    content.querySelectorAll("a[href]").forEach(function (a) {
      var href = a.getAttribute("href");
      if (href.indexOf("msk-absent:") === 0) { a.removeAttribute("href"); a.className = "missing"; a.title = "Note absente de la mission"; return; }
      if (href.indexOf("msk:") === 0) { a.setAttribute("href", "#f=" + encodeURIComponent(unescapeUri(href.slice(4)))); return; }
      if (/^(https?:|mailto:)/i.test(href)) { a.target = "_blank"; a.rel = "noopener noreferrer"; return; }
      if (href.charAt(0) === "#") return;
      var target = resolve(path, href);
      if (target) a.setAttribute("href", "#f=" + encodeURIComponent(target));
      else { a.removeAttribute("href"); a.className = "missing"; a.title = "Fichier absent de la mission"; }
    });
    content.querySelectorAll("img[src]").forEach(function (img) {
      var src = img.getAttribute("src"), target = src.indexOf("msk:") === 0 ? unescapeUri(src.slice(4)) : (/^[a-z]+:/i.test(src) ? "" : resolve(path, src));
      if (target) img.setAttribute("src", raw(target));
      else { var note = el("span", {class: "muted small"}, "[image hors de la mission : " + (img.getAttribute("alt") || src) + "]"); img.replaceWith(note); }
    });
  }

  function callouts(content) {
    content.querySelectorAll("blockquote").forEach(function (q) {
      var first = q.querySelector("p");
      var m = first && /^\s*\[!([\w-]+)\][+-]?\s*([^\n]*)/.exec(first.textContent);
      if (!m) return;
      q.classList.add("callout", "c-" + m[1].toLowerCase());
      var title = el("span", {class: "ctitle"}, m[2] || m[1].charAt(0).toUpperCase() + m[1].slice(1));
      var node = first.firstChild;  // retire le marqueur [!type] Titre de la première ligne
      if (node && node.nodeType === 3) {
        var rest = node.textContent.replace(/^\s*\[![\w-]+\][+-]?[^\n]*\n?/, "");
        node.textContent = rest;
      }
      first.insertBefore(title, first.firstChild);
    });
  }

  function diagrams(content) {
    var nodes = Array.prototype.slice.call(content.querySelectorAll("pre > code.language-mermaid"));
    if (!nodes.length) return;
    var blocks = nodes.map(function (code) {
      var pre = code.parentNode, box = el("pre", {class: "mermaid"}, code.textContent);
      pre.replaceWith(box); return box;
    });
    if (!window.mermaid) return;
    var dark = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches;
    window.mermaid.initialize({startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default", fontFamily: "inherit"});
    window.mermaid.run({nodes: blocks, suppressErrors: true}).catch(function () { /* schéma laissé en texte */ });
  }

  // -- message à l'agent : la porte écrit le texte, le même que celui affiché ------------------------
  function post(action, header, data) {
    var headers = {"Content-Type": "application/json"};
    headers[header] = "1";
    return fetch(API + action, {method: "POST", headers: headers, credentials: "same-origin", body: JSON.stringify(data)})
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (answer) {
        if (!r.ok) throw new Error(answer.error || "code " + r.status); return answer; }); });
  }

  function offer(id, text, data, done) {  // bloc « Prévenir l'agent » d'un dialogue : texte affiché, bouton, résultat
    var button = $(id), state = $(id + "-etat");
    var say = function (message, kind) { state.textContent = message; state.className = "small" + (kind ? " " + kind : ""); };
    button.parentNode.querySelector(".msg").textContent = text;
    button.closest(".tell").hidden = false;
    button.disabled = false;
    say("");
    button.onclick = function () {
      button.disabled = true;
      say("Envoi…");
      post("message", "X-Myskills-Message", data).then(function () {
        say("Message envoyé : l’agent répond dans la conversation.", "ok");
        if (done) done();
      }).catch(function (e) { say("Pas encore envoyé : " + e.message + ".", "err"); button.disabled = false; });
    };
  }

  // -- dépôt ------------------------------------------------------------------------------------
  var sent = [];
  function openUpload() { var d = $("depot"); if (!d.open) d.showModal(); }

  function send(file) {
    var li = el("li"), name = el("span", {class: "fname"}, file.name), st = el("span", {class: "st"}, "En attente");
    var bar = el("progress", {max: "100", value: "0"});
    li.append(name, st, bar); $("envois").appendChild(li);
    if (file.size > maxMb * 1024 * 1024) { st.textContent = "Trop gros (" + maxMb + " Mo au plus)"; st.className = "st err"; bar.remove(); return Promise.resolve(); }
    return new Promise(function (done) {
      var xhr = new XMLHttpRequest();
      xhr.open("PUT", API + "depot?nom=" + encodeURIComponent(file.name));
      xhr.setRequestHeader("X-Myskills-Depot", "1");
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.upload.onprogress = function (e) { if (e.lengthComputable) { bar.value = Math.round(100 * e.loaded / e.total); st.textContent = bar.value + " %"; } };
      xhr.onload = function () {
        var data = {}; try { data = JSON.parse(xhr.responseText); } catch (e) { /* réponse non JSON */ }
        bar.remove();
        if (xhr.status === 201 && data.path) { st.textContent = "Déposé : " + data.path; st.className = "st ok"; sent.push(data.path); }
        else { st.textContent = "Refusé : " + (data.error || ("code " + xhr.status)); st.className = "st err"; }
        done();
      };
      xhr.onerror = function () { bar.remove(); st.textContent = "Échec de l’envoi (session injoignable)"; st.className = "st err"; done(); };
      xhr.send(file);
    });
  }

  function sendAll(list) {
    var chain = Promise.resolve();
    Array.prototype.forEach.call(list, function (file) { chain = chain.then(function () { return send(file); }); });
    chain.then(function () {
      if (!sent.length) return;
      var paths = sent.slice(), many = paths.length > 1;
      offer("prevenir", "J’ai déposé " + (many ? "ces documents" : "ce document") + " : " + paths.join(", ") + (many ? ". Prends-les" : ". Prends-le") + " en compte pour la mission.",
            {type: "depot", paths: paths}, function () { sent = sent.filter(function (p) { return paths.indexOf(p) < 0; }); });
      load();
    });
  }

  // -- photos d'étape -----------------------------------------------------------------------------
  var KIND = {photo: "Photo", validation: "Validation", retour: "Retour"};
  function openPhotos() { var d = $("photos"); if (!d.open) d.showModal(); photoList(); }

  function status(text, kind) { var s = $("photo-etat"); s.textContent = text || ""; s.className = "small" + (kind ? " " + kind : ""); }

  function call(action, query) {
    return fetch(API + action + "?" + query, {method: "POST", headers: {"X-Myskills-Photo": "1"}, credentials: "same-origin"})
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) throw new Error(data.error || "code " + r.status); return data; }); });
  }

  function photoList() {
    return fetch(API + "photos", {headers: {Accept: "application/json"}, cache: "no-store"})
      .then(function (r) { if (!r.ok) throw new Error("code " + r.status); return r.json(); })
      .then(function (data) {
        var list = $("liste-photos"), items = data.photos || [];
        list.replaceChildren();
        if (!items.length) list.appendChild(el("li", {class: "muted"}, "Aucune photo pour l’instant."));
        items.forEach(function (p) {
          var li = el("li"), what = el("div", {class: "what"}), label = el("span", {class: "label"});
          label.append(el("span", {class: "kind k-" + p.kind}, KIND[p.kind] || p.kind), document.createTextNode(p.label));
          what.append(label, el("span", {class: "when"}, new Date(p.at * 1000).toLocaleString("fr-FR", {dateStyle: "medium", timeStyle: "short"})));
          li.appendChild(what);
          li.appendChild(back(p, data.busy));
          list.appendChild(li);
        });
      })
      .catch(function (e) { status("Photos illisibles (" + e.message + ").", "err"); });
  }

  function back(p, busy) {
    var acts = el("div", {class: "acts"}), go = el("button", {class: "btn small", type: "button"}, "Revenir à cette photo");
    if (busy) { go.disabled = true; go.title = "L’agent travaille : attendez la fin de sa réponse"; }
    go.addEventListener("click", function () {
      var yes = el("button", {class: "btn small danger", type: "button"}, "Confirmer le retour");
      var no = el("button", {class: "btn small", type: "button"}, "Annuler");
      no.addEventListener("click", function () { acts.replaceChildren(go); });
      yes.addEventListener("click", function () {
        yes.disabled = no.disabled = true;
        status("Retour en cours…");
        call("retour", "id=" + encodeURIComponent(p.id)).then(function (data) {
          status("Mission remise comme à la photo « " + data.label + " » (" + data.changed + " fichier(s)). L’état d’avant reste dans les photos.", "ok");
          offer("prevenir-retour", "Je suis revenu à la photo « " + data.label + " ». Refais le point sur la mission avant de continuer.", {type: "retour", id: p.id});
          load(); photoList();
        }).catch(function (e) { status("Retour refusé : " + e.message, "err"); acts.replaceChildren(go); });
      });
      acts.replaceChildren(yes, no);
      status("Les fichiers de la mission reviendront à cet état ; l’état actuel est gardé dans une photo.");
    });
    acts.appendChild(go);
    return acts;
  }

  document.addEventListener("DOMContentLoaded", function () {
    $("ouvrir-photos").addEventListener("click", openPhotos);
    $("prendre").addEventListener("submit", function (e) {
      e.preventDefault();
      var name = $("nom-photo").value.trim();
      if (!name) { status("Donnez un nom parlant à la photo.", "err"); $("nom-photo").focus(); return; }
      status("Photo en cours…");
      call("photo", "nom=" + encodeURIComponent(name)).then(function () {
        $("nom-photo").value = ""; status("Photo « " + name + " » prise.", "ok"); photoList();
      }).catch(function (err) { status("Photo refusée : " + err.message, "err"); });
    });
    $("photos").addEventListener("close", function () { if (location.hash === "#photos") history.replaceState(null, "", location.pathname); });
  });

  document.addEventListener("DOMContentLoaded", function () {
    $("filtre").addEventListener("input", tree);
    $("ouvrir-depot").addEventListener("click", openUpload);
    $("choix").addEventListener("change", function (e) { sendAll(e.target.files); e.target.value = ""; });
    var zone = $("zone");
    ["dragenter", "dragover"].forEach(function (t) { zone.addEventListener(t, function (e) { e.preventDefault(); zone.classList.add("over"); }); });
    ["dragleave", "drop"].forEach(function (t) { zone.addEventListener(t, function (e) { e.preventDefault(); zone.classList.remove("over"); }); });
    zone.addEventListener("drop", function (e) { if (e.dataTransfer && e.dataTransfer.files.length) sendAll(e.dataTransfer.files); });
    $("depot").addEventListener("close", function () { if (location.hash === "#deposer") history.replaceState(null, "", location.pathname); });
    window.addEventListener("hashchange", route);
    load().then(route);
  });
})();
