# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.48,<2"]
# ///
"""Contrôles automatiques d'accessibilité (RGAA 4.1.2) de pages HTML locales, dans un navigateur local.

Chaque page est ouverte par Playwright, réseau coupé (seuls les fichiers de son dossier sont servis) ;
un script évalué dans la page repère les non-conformités détectables sans jugement et les rattache à un
critère RGAA : image sans alternative (1.1), cadre sans titre (2.1), contraste du texte (3.2), vidéo sans
sous-titres (4.3), tableau sans en-tête (5.6), lien ou bouton sans intitulé (6.2, 11.9), doctype (8.1),
identifiants dupliqués (8.2), langue absente ou invalide (8.3, 8.4), titre de page (8.5), hiérarchie des
titres (9.1), zone principale (9.2), zoom bloqué (10.4), défilement horizontal à 320 px (10.11), champ
sans étiquette (11.1), rafraîchissement automatique (13.1). Ces contrôles ne prouvent jamais une
conformité : ils préremplissent la grille de `rgaa_review.py --draft`.

    uv run scripts/rgaa_audit.py PAGE.html|DOSSIER [...] --out auto.json
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import local_tools  # noqa: E402

REFLOW = 320  # critère 10.11 : largeur de 320 px sans défilement horizontal
MAX_PER_RULE = 20  # constats gardés par règle et par page (le compte reste exact)
TYPES = {".html": "text/html", ".htm": "text/html", ".css": "text/css", ".js": "text/javascript",
         ".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".gif": "image/gif", ".webp": "image/webp", ".vtt": "text/vtt", ".mp4": "video/mp4",
         ".woff2": "font/woff2", ".woff": "font/woff"}

AUDIT_JS = r"""() => {
const out = [];
const sel = e => {
  if (!e) return 'document';
  let s = e.tagName.toLowerCase();
  if (e.id) return s + '#' + e.id;
  if (typeof e.className === 'string' && e.className.trim()) s += '.' + e.className.trim().split(/\s+/)[0];
  const p = e.parentElement;
  if (p) { const same = [...p.children].filter(c => c.tagName === e.tagName);
           if (same.length > 1) s += ':nth-of-type(' + (same.indexOf(e) + 1) + ')';
           if (p !== document.body && p !== document.documentElement) s = sel(p) + ' > ' + s; }
  return s;
};
const add = (criterion, rule, e, message) => out.push({criterion, rule, selector: sel(e),
  text: e ? ((e.textContent || '').trim() || e.getAttribute('src') || '').replace(/\s+/g, ' ').slice(0, 60) : '', message});
const hidden = e => { const s = getComputedStyle(e);
  return s.display === 'none' || s.visibility === 'hidden' || !!e.closest('[aria-hidden="true"],[hidden]'); };
const aria = e => { const ids = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
  const t = ids.map(id => document.getElementById(id)).filter(Boolean).map(x => x.textContent).join(' ').trim();
  return t || (e.getAttribute('aria-label') || '').trim(); };
const label = e => aria(e) || (e.textContent || '').trim() || (e.getAttribute('title') || '').trim()
  || [...e.querySelectorAll('img[alt],[role=img][aria-label]')].map(i => i.getAttribute('alt') || i.getAttribute('aria-label')).join('').trim();
for (const img of document.querySelectorAll('img')) {
  const role = img.getAttribute('role');
  if (!hidden(img) && !img.hasAttribute('alt') && !aria(img) && role !== 'presentation' && role !== 'none')
    add('1.1', 'img-alt', img, 'image sans attribut alt');
}
for (const a of document.querySelectorAll('area[href]'))
  if (!a.hasAttribute('alt') && !aria(a)) add('1.1', 'area-alt', a, "zone d'image réactive sans alt");
for (const i of document.querySelectorAll('input[type=image]'))
  if (!hidden(i) && !(i.getAttribute('alt') || '').trim() && !aria(i)) add('1.1', 'input-image-alt', i, 'bouton image sans alternative');
for (const s of document.querySelectorAll('[role=img]:not(img)')) {
  const t = s.querySelector('title');
  if (!hidden(s) && !aria(s) && !(t && t.textContent.trim())) add('1.1', 'role-img', s, 'image (role="img") sans alternative');
}
for (const f of document.querySelectorAll('iframe,frame'))
  if (!(f.getAttribute('title') || '').trim()) add('2.1', 'frame-title', f, 'cadre sans attribut title');
for (const v of document.querySelectorAll('video'))
  if (!v.querySelector('track[kind=captions],track[kind=subtitles]')) add('4.3', 'video-captions', v, 'vidéo sans piste de sous-titres (track)');
for (const t of document.querySelectorAll('table')) {
  const r = t.getAttribute('role');
  if (r !== 'presentation' && r !== 'none' && !hidden(t) && !t.querySelector('th,[role=columnheader],[role=rowheader]'))
    add('5.6', 'table-headers', t, 'tableau sans en-tête (th) ni role="presentation"');
}
for (const a of document.querySelectorAll('a[href]'))
  if (!hidden(a) && !label(a)) add('6.2', 'link-name', a, 'lien sans intitulé');
if (!document.doctype) add('8.1', 'doctype', null, 'type de document (doctype) absent');
const seen = {};
for (const e of document.querySelectorAll('[id]')) seen[e.id] = (seen[e.id] || 0) + 1;
for (const [id, n] of Object.entries(seen)) if (n > 1) add('8.2', 'duplicate-id', null, `identifiant « ${id} » présent ${n} fois`);
const lang = (document.documentElement.getAttribute('lang') || document.documentElement.getAttribute('xml:lang') || '').trim();
if (!lang) add('8.3', 'html-lang', null, 'langue par défaut absente (attribut lang de <html>)');
else if (!/^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$/.test(lang)) add('8.4', 'lang-valid', null, 'code de langue non valide : ' + lang);
if (!document.title.trim()) add('8.5', 'page-title', null, 'page sans titre (<title>)');
const hs = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')].filter(h => !hidden(h));
const level = h => +(h.getAttribute('aria-level') || (/^H\d$/.test(h.tagName) ? h.tagName[1] : 2));
if (!hs.length) add('9.1', 'headings', null, 'aucun titre (h1 à h6)');
else {
  if (!hs.some(h => level(h) === 1)) add('9.1', 'h1', null, 'aucun titre de niveau 1');
  let prev = 0;
  for (const h of hs) { const l = level(h);
    if (!h.textContent.trim()) add('9.1', 'heading-empty', h, 'titre vide');
    if (prev && l > prev + 1) add('9.1', 'heading-skip', h, `niveau de titre sauté : h${prev} puis h${l}`);
    prev = l; }
}
if (!document.querySelector('main,[role=main]')) add('9.2', 'main', null, 'aucune zone principale (<main>)');
const vp = document.querySelector('meta[name=viewport]');
if (vp) { const c = (vp.getAttribute('content') || '').replace(/\s/g, '').toLowerCase(); const m = c.match(/maximum-scale=([\d.]+)/);
  if (/user-scalable=(no|0)/.test(c) || (m && +m[1] < 2)) add('10.4', 'viewport-zoom', vp, 'zoom bloqué par la balise viewport'); }
for (const f of document.querySelectorAll('input,select,textarea')) {
  const t = (f.getAttribute('type') || '').toLowerCase();
  if (['hidden', 'submit', 'reset', 'button', 'image'].includes(t) || hidden(f)) continue;
  const lab = (f.id && document.querySelector('label[for="' + CSS.escape(f.id) + '"]')) || f.closest('label');
  if (!(lab && lab.textContent.trim()) && !aria(f) && !(f.getAttribute('title') || '').trim()) add('11.1', 'field-label', f, 'champ sans étiquette');
}
for (const b of document.querySelectorAll('button,[role=button],input[type=button]'))
  if (!hidden(b) && !label(b) && !(b.value || '').trim()) add('11.9', 'button-name', b, 'bouton sans intitulé');
if (document.querySelector('meta[http-equiv="refresh" i]')) add('13.1', 'meta-refresh', null, 'rafraîchissement ou redirection automatique (meta refresh)');
const rgb = c => { const m = (c || '').match(/rgba?\(([^)]+)\)/); if (!m) return null;
  const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(parseFloat);
  return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1}; };
const over = (c, base) => ({r: c.r * c.a + base.r * (1 - c.a), g: c.g * c.a + base.g * (1 - c.a), b: c.b * c.a + base.b * (1 - c.a)});
const back = e => { const layers = [];
  for (let x = e; x; x = x.parentElement) { const s = getComputedStyle(x);
    if (s.backgroundImage && s.backgroundImage !== 'none') return null;
    const c = rgb(s.backgroundColor); if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break; } }
  return layers.reverse().reduce((base, c) => over(c, base), {r: 255, g: 255, b: 255}); };
const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
const done = new Set();
const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
for (let n = walker.nextNode(); n; n = walker.nextNode()) {
  const e = n.parentElement;
  if (!e || done.has(e) || !n.textContent.trim() || ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(e.tagName)) continue;
  done.add(e);
  if (hidden(e) || e.closest(':disabled,[aria-disabled="true"]')) continue;
  const s = getComputedStyle(e), bg = back(e), fg = rgb(s.color);
  if (!bg || !fg) continue;
  const c = over(fg, bg), l1 = lum(c), l2 = lum(bg);
  const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  const size = parseFloat(s.fontSize), bold = parseInt(s.fontWeight, 10) >= 700;
  const need = size >= 24 || (bold && size >= 18.5) ? 3 : 4.5;
  if (ratio + 1e-9 < need) add('3.2', 'contrast', e, `contraste ${ratio.toFixed(2)}:1, ${need}:1 attendu (${Math.round(size)} px${bold ? ', gras' : ''})`);
}
return {title: document.title.trim(), lang, findings: out};
}"""


def pages_of(paths: list[Path], report: dict) -> list[Path]:
    pages = []
    for path in paths:
        if path.is_dir():
            found = sorted(p for p in path.iterdir() if p.suffix.lower() in (".html", ".htm"))
            if not found:
                report["errors"].append(f"{path} : aucune page .html dans ce dossier")
            pages += found
        elif path.is_file() and path.suffix.lower() in (".html", ".htm"):
            pages.append(path)
        else:
            report["errors"].append(f"{path} : page .html introuvable")
    return list(dict.fromkeys(p.resolve() for p in pages))


def audit(pages: list[Path]) -> tuple[list[dict], list[str]]:
    """Ouvre chaque page réseau coupé, sert seulement les fichiers de son dossier, rend les constats."""
    from playwright.sync_api import sync_playwright

    blocked: list[str] = []
    results = []

    def handlers(root: Path):
        def serve(route):
            rel = route.request.url.split("://local.myskills/", 1)[1].split("?")[0].split("#")[0]
            path = (root / rel).resolve()
            if path.is_file() and root in path.parents:
                route.fulfill(body=path.read_bytes(), content_type=TYPES.get(path.suffix.lower(), "application/octet-stream"))
            else:
                route.fulfill(status=404, body="")

        def block(route):
            blocked.append(route.request.url[:80])
            route.abort()
        return serve, block

    with sync_playwright() as pw:
        browser = local_tools.launch_chromium(pw)
        try:
            for page_path in pages:
                serve, block = handlers(page_path.parent)
                found = {}
                for width in (1280, REFLOW):
                    page = browser.new_page(viewport={"width": width, "height": 800})
                    page.route("**/*", block)
                    page.route("http://local.myskills/**", serve)
                    page.goto(f"http://local.myskills/{page_path.name}", wait_until="load")
                    if width == REFLOW:
                        if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
                            found["findings"].append({"criterion": "10.11", "rule": "reflow", "selector": "document", "text": "",
                                                      "message": f"défilement horizontal à {REFLOW} px de large"})
                    else:
                        found = page.evaluate(AUDIT_JS)
                    page.close()
                results.append({"page": page_path, **found})
        finally:
            browser.close()
    return results, sorted(set(blocked))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pages", type=Path, nargs="+", help="pages .html ou dossiers qui en contiennent")
    parser.add_argument("--out", type=Path, required=True, help="constats automatiques (auto.json) pour rgaa_review.py --draft")
    args = parser.parse_args()
    report = {"pages": 0, "findings": 0, "criteria": {}, "blocked": [], "output": None, "errors": [], "warnings": []}

    def done(code: int) -> int:
        print(json.dumps(report, ensure_ascii=False))
        return code

    pages = pages_of(args.pages, report)
    if report["errors"]:
        return done(1)
    try:
        results, blocked = audit(pages)
    except ImportError:
        report["errors"].append("Playwright manquant : lancez ce script avec `uv run`")
        return done(1)
    except local_tools.PackageError as error:
        report["errors"].append(str(error))
        return done(1)
    entries, counts = [], {}
    common = Path(os.path.commonpath([p.parent for p in pages]))  # noms courts, relatifs au dossier commun
    for result in results:
        name = result["page"].relative_to(common).as_posix()
        kept, per_rule, truncated = [], {}, 0
        for finding in result["findings"]:
            counts[finding["criterion"]] = counts.get(finding["criterion"], 0) + 1
            per_rule[finding["rule"]] = per_rule.get(finding["rule"], 0) + 1
            if per_rule[finding["rule"]] <= MAX_PER_RULE:
                kept.append(finding)
            else:
                truncated += 1
        entries.append({"page": name, "title": result["title"], "lang": result["lang"],
                        "findings": kept, "truncated": truncated})
    key = lambda c: tuple(int(x) for x in c.split("."))  # noqa: E731
    criteria = {c: counts[c] for c in sorted(counts, key=key)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"tool": "rgaa_audit.py", "rgaa": "4.1.2", "pages": entries, "criteria": criteria},
                                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report.update(pages=len(entries), findings=sum(counts.values()), criteria=criteria, blocked=blocked, output=str(args.out))
    if blocked:
        report["warnings"].append(f"{len(blocked)} ressource(s) externe(s) non chargée(s) (réseau coupé) : {blocked[0]}")
    report["warnings"].append("contrôles automatiques seulement : la conformité se juge critère par critère (rgaa_review.py)")
    return done(0)


if __name__ == "__main__":
    sys.exit(main())
