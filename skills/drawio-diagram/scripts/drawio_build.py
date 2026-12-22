# /// script
# requires-python = ">=3.10"
# ///
"""Construit un schéma draw.io à partir d'une description simplifiée.

Même description JSON que excalidraw_build.py (skill excalidraw-diagram) :
titre, éléments par rôle de la charte, flèches par identifiant. Sortie : un
fichier `.drawio` en XML clair, aux styles de la charte, avec titre et
légende, que l'on ouvre et retouche dans draw.io. Le fichier est ensuite
vérifié comme par check_drawio.py ; le rapport JSON reprend ses erreurs et
avertissements.

Les positions sont facultatives : sans elles, le script place les formes en
colonnes dans le sens des flèches, replie ce qui serait étalé sur une ligne,
entoure les éléments d'une zone (`zone`) et fait contourner les formes aux
flèches (lib/diagram_layout.py). Une grille `row`, `col` qui tient sur une
seule ligne est refaite de même ; le rapport cite ces pages dans `placed`.

Une description peut aussi contenir `pages` : une liste de descriptions
(`name`, `title`, `elements`), une page draw.io par vue.

    uv run scripts/drawio_build.py SCHEMA.json [--out SCHEMA.drawio] [--export png|svg]

Avec --export, le schéma est aussi exporté (skill diagram-export) dans le même
appel ; le rapport donne l'image dans `export`.
"""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from diagram_layout import anchors, place_elements, route, wrap_text  # noqa: E402
from drawio_xml import br, edge, new_file, new_page, text_size, text_width, vertex, waypoints, write  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402
from check_drawio import check  # noqa: E402
from skill_paths import export_image  # noqa: E402

TEXT, ARROW = "#1f2937", "#374151"
BASE = "whiteSpace=wrap;html=1;fontColor=#1f2937;fontSize=14;"
# Rôle -> (style draw.io de la charte, nom dans la légende).
ROLES = {
    "person": ("shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;"
               "fillColor=#fef3c7;strokeColor=#b45309;fontColor=#1f2937;fontSize=14;", "Personne"),
    "system": ("rounded=1;" + BASE + "fillColor=#dbeafe;strokeColor=#1d4ed8;", "Notre système"),
    "external": ("rounded=1;dashed=1;" + BASE + "fillColor=#f3f4f6;strokeColor=#6b7280;", "Système externe"),
    "db": ("shape=cylinder3;boundedLbl=1;size=12;" + BASE + "fillColor=#dcfce7;strokeColor=#15803d;", "Stockage"),
    "queue": ("shape=parallelogram;perimeter=parallelogramPerimeter;" + BASE
              + "fillColor=#f3e8ff;strokeColor=#7e22ce;", "File, évènement"),
    "alert": ("rounded=0;" + BASE + "fillColor=#fee2e2;strokeColor=#b91c1c;", "Point de vigilance"),
    "zone": ("rounded=1;dashed=1;whiteSpace=wrap;html=1;fillColor=none;strokeColor=#9ca3af;"
             "verticalAlign=top;align=left;spacingLeft=8;fontColor=#6b7280;fontSize=14;", None),
    "note": ("text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontColor=#1f2937;fontSize=14;", None),
}
SHAPES = {"rectangle": "rounded=1;", "ellipse": "ellipse;", "diamond": "rhombus;"}
EDGE = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeColor=#374151;fontColor=#1f2937;fontSize=12;" \
       "labelBackgroundColor=#ffffff;"
SYNC, ASYNC = EDGE + "endArrow=block;endFill=1;", EDGE + "dashed=1;endArrow=open;"
TITLE = "text;html=1;fontSize=20;fontStyle=1;align=left;verticalAlign=middle;fontColor=#1f2937;"
W, H = 180, 80
WIDE = 26  # caractères par ligne au-delà desquels un libellé est coupé


def build_page(spec: dict, name: str, errors: list, warnings: list, placed: list) -> ET.Element:
    diagram, root = new_page(f"p-{name}", name)
    items = spec.get("elements", [])
    nodes = [i for i in items if "from" not in i]
    arrows = [i for i in items if "from" in i]
    # Les zones d'abord : draw.io dessine les cellules dans l'ordre, elles restent derrière.
    nodes.sort(key=lambda i: 0 if i.get("role") == "zone" else 1)

    drawn, sizes, roles_used = {}, {}, []
    for item in nodes:
        cid = str(item.get("id") or f"n{len(drawn) + 1}")
        if cid in drawn:
            errors.append(f"{name} : identifiant en double « {cid} »")
            continue
        role = item.get("role", "system")
        if role not in ROLES:
            errors.append(f"{name} : {cid}, rôle inconnu « {role} » ({', '.join(ROLES)})")
            role = "system"
        style = ROLES[role][0]
        if item.get("shape") in SHAPES and role not in ("zone", "note"):
            style = SHAPES[item["shape"]] + style.split(";", 1)[1]
        text = str(item.get("label", ""))
        if role != "zone" and "w" not in item:
            text = wrap_text(text, WIDE)
        tw, th = text_size(text, 14) if text else (0, 0)
        w = float(item.get("w", max(W, tw + 30)))
        h = float(item.get("h", max(H, th + 20)))
        if role == "person":
            w, h = float(item.get("w", 40)), float(item.get("h", 70))
        drawn[cid] = ({**item, "id": cid, "role": role, **({"mid": h / 2} if role == "person" else {})}, style, text, w, h)
        # Une personne occupe aussi la place de son libellé, sous la silhouette.
        sizes[cid] = (max(w, tw), h + th + 4) if role == "person" else (w, h)
        if role not in ("zone", "note") and role not in roles_used:
            roles_used.append(role)

    links = []
    for item in arrows:
        source, target = str(item["from"]), str(item.get("to"))
        cid = str(item.get("id") or f"{source}-{target}")
        if source not in drawn or target not in drawn:
            errors.append(f"{name} : flèche {cid}, forme inconnue ({source} -> {target})")
            continue
        links.append((cid, source, target, wrap_text(str(item.get("label", "")), WIDE), item.get("style") == "async"))

    unplaced: list[str] = []
    boxes, auto = place_elements([d[0] for d in drawn.values()],
                                 [(s, t, text_width(label, 12)) for _, s, t, label, _ in links], sizes,
                                 lambda node: text_width(str(node.get("label", "")), 14), unplaced)
    errors += [f"{name} : {problem}" for problem in unplaced]
    if auto:
        placed.append(name)
    shapes, titles = {}, []
    # Le cadre qui en contient un autre d'abord, pour rester derrière lui.
    for cid in sorted(drawn, key=lambda c: -boxes[c][2] * boxes[c][3] if drawn[c][0]["role"] == "zone" else 1):
        item, style, text, w, h = drawn[cid]
        x, y, bw, bh = boxes[cid]
        zone = item["role"] == "zone"
        rect = (x, y, bw, bh) if zone else (x + (bw - w) / 2, y, w, h)
        vertex(root, cid, br(text), style, *rect)
        shapes[cid] = {"rect": rect, "area": (x, y, bw, bh), "group": zone, "label_below": item["role"] == "person"}
        if zone and text:
            titles.append((x, y, text_width(text, 14) + 16, 28))
    ways = route(shapes, [(s, t) for _, s, t, _, _ in links], titles,
                 [text_size(label, 12) if label else (0, 0) for _, _, _, label, _ in links])
    for (cid, source, target, label, dashed), way in zip(links, ways):
        style = (ASYNC if dashed else SYNC) + (anchors(way) if way else "")
        _, geometry = edge(root, cid, br(label), style, source, target)
        if way and way["points"]:
            waypoints(geometry, way["points"])
        if way and way.get("label"):
            geometry.set("x", f"{way['label']:g}")

    count = len([n for n in nodes if n.get("role") not in ("zone", "note")])
    if str(spec.get("audience", "")).startswith("non") and count > 7:
        warnings.append(f"{name} : {count} éléments pour un public non technique (7 maximum)")
    shown = list(boxes.values()) or [(0, 0, 0, 0)]
    left, top = min(b[0] for b in shown), min(b[1] for b in shown)
    right = max(b[0] + b[2] for b in shown)
    if spec.get("title"):
        vertex(root, "title", str(spec["title"]), TITLE, left, top - 60, max(400, len(spec["title"]) * 12), 30)
    legend = spec.get("legend", "auto")
    has_async = any(a.get("style") == "async" for a in arrows)
    if legend and (legend is True or len(roles_used) > 1 or has_async):
        lx = right + 80
        vertex(root, "legend-title", "Légende", "text;html=1;fontStyle=1;align=left;fontColor=#1f2937;fontSize=14;",
             lx, top, 120, 20)
        side = "labelPosition=right;verticalLabelPosition=middle;align=left;spacingLeft=8;"
        for row, role in enumerate(roles_used, 1):
            style = ROLES[role][0].replace("verticalLabelPosition=bottom;verticalAlign=top;", "")
            vertex(root, f"legend-{role}", ROLES[role][1], side + style.replace("fontSize=14;", "fontSize=12;"),
                 lx + (18 if role == "person" else 0), top + row * 32, 12 if role == "person" else 30, 20)
        if has_async:
            vertex(root, "legend-async", "Asynchrone", side + "shape=line;dashed=1;html=1;strokeColor=#374151;"
                 "fontColor=#1f2937;fontSize=12;", lx, top + (len(roles_used) + 1) * 32, 30, 20)
    return diagram


def build(spec: dict) -> tuple[ET.Element, list[str], list[str], list[str]]:
    errors, warnings, placed = [], [], []
    mxfile = new_file()
    pages = spec.get("pages") or [spec]
    for number, page in enumerate(pages, 1):
        name = str(page.get("name") or page.get("title") or f"Page-{number}")
        mxfile.append(build_page({"audience": spec.get("audience"), **page}, name, errors, warnings, placed))
    return mxfile, errors, warnings, placed


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", type=Path, nargs="?")
    parser.add_argument("--out", type=Path, help="fichier .drawio (défaut : même nom)")
    parser.add_argument("--export", choices=["png", "svg"],
                        help="exporte aussi l'image (skill diagram-export) : construire et rendre en un appel")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(__file__)
        return 0
    if not args.spec:
        parser.error("description JSON attendue")
    # Description validée contre le schéma d'entrée du contract.json avant tout traitement.
    spec, invalid = read_spec(args.spec, __file__)
    if invalid:
        print(json.dumps({"input": str(args.spec), "errors": invalid, "warnings": []}, ensure_ascii=False))
        return 1
    mxfile, errors, warnings, placed = build(spec)
    name = args.spec.name.removesuffix(".json").removesuffix(".diagram")
    out = args.out or args.spec.with_name(name + ".drawio")
    report = {"input": str(args.spec), "output": None, "pages": len(mxfile), "shapes": 0, "placed": placed,
              "errors": errors, "warnings": warnings}
    if not errors:
        write(mxfile, out)
        checked = check(out)
        report.update(output=str(out), shapes=checked["shapes"], review_image=checked["review_image"])
        report["errors"] += checked["errors"]
        report["warnings"] += checked["warnings"]
    if args.export and not report["errors"]:
        report["export"], failed = export_image(out, args.export)
        report["errors"] += failed
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
