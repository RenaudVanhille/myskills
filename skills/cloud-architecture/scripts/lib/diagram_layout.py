"""Mise en page automatique des schémas : place les formes dans le sens des flux et trace les flèches.

Le modèle décrit les formes, leurs groupes et leurs flux ; ce module décide
des positions, pour qu'un schéma ne s'étale jamais sur une seule ligne :

- `arrange` range les formes en colonnes dans le sens des flux (chaque forme
  à droite de celles qui l'appellent), groupe par groupe, et replie sur
  plusieurs rangées ce qui est trop large, jusqu'à une page lisible ;
- `route` trace chaque flèche à angles droits en contournant les formes, en
  évitant de suivre ou de croiser les autres.

Une boîte est un dictionnaire `id`, `w`, `h`, et pour un groupe `children`,
`header` (hauteur du titre), `pad`, `min_w`, avec `layout` (row, column) ou
`wrap` s'ils sont imposés. `arrange` y écrit `x` et `y`, relatifs au groupe.

Source : shared/scripts/diagram_layout.py, copiée dans scripts/lib/ des
skills qui dessinent par scripts/build.py. Ne modifiez pas les copies.
"""

import heapq
import math

MAX_RATIO = 2.6      # largeur / hauteur au-delà de laquelle une page est repliée
TARGET = 1.7         # proportions visées en repliant
STRETCHED = 3.5      # au-delà (ou en dessous de l'inverse), un schéma terminé est signalé comme étiré
FEW = 4              # jusqu'à ce nombre de formes, une seule ligne reste lisible
STACK = 3            # formes sans flux entre elles empilées dans un groupe
TITLE_BAND = 60      # hauteur du titre, comptée dans les proportions de la page
LIMITS = (float("inf"), 1500, 1250, 1000, 850, 700, 550, 400)  # largeurs essayées, de la plus large à la plus étroite


def leaves(boxes: list[dict]) -> int:
    return sum(leaves(b["children"]) if b.get("children") else 1 for b in boxes)


def lifted(children: list[dict], flows: list[tuple]) -> list[tuple]:
    """Flux ramenés aux enfants d'un niveau : (indice de départ, d'arrivée, largeur du libellé)."""
    owner = {}

    def own(box, index):
        owner[box["id"]] = index
        for child in box.get("children", []):
            own(child, index)
    for index, box in enumerate(children):
        own(box, index)
    return [(owner[a], owner[b], width) for a, b, width in flows
            if a in owner and b in owner and owner[a] != owner[b]]


def ranks(count: int, links: list[tuple]) -> list[list[int]]:
    """Colonnes dans le sens des flux : chaque forme une colonne après la plus lointaine de celles qui l'appellent
    (boucles ignorées) ; dans une colonne, l'ordre des appelants limite les croisements ; une forme sans flux va
    dans la colonne la moins remplie."""
    after: dict[int, list[int]] = {i: [] for i in range(count)}
    for a, b, *_ in links:
        if b not in after[a]:
            after[a].append(b)
    called = {b for targets in after.values() for b in targets}
    state, forward = {}, []
    # Parcours en profondeur (sans récursion) depuis les sources : un arc vers une forme en cours est une boucle.
    for start in [i for i in range(count) if i not in called] + list(range(count)):
        if start in state:
            continue
        state[start] = "en-cours"
        stack = [(start, iter(after[start]))]
        while stack:
            node, rest = stack[-1]
            nxt = next(rest, None)
            if nxt is None:
                state[node] = "fait"
                stack.pop()
            elif state.get(nxt) != "en-cours":
                forward.append((node, nxt))
                if nxt not in state:
                    state[nxt] = "en-cours"
                    stack.append((nxt, iter(after[nxt])))
    rank = {i: 0 for i in range(count)}
    for _ in range(count):  # chemin le plus long
        moved = False
        for a, b in forward:
            if rank[b] < rank[a] + 1:
                rank[b], moved = rank[a] + 1, True
        if not moved:
            break
    linked = {i for a, b, *_ in links for i in (a, b)}
    # Une source part juste avant la première forme qu'elle appelle, plutôt que loin à gauche.
    for i in linked - called:
        rank[i] = max(0, min(rank[b] for b in after[i]) - 1)
    columns: list[list[int]] = [[] for _ in range(max(rank.values(), default=0) + 1)]
    for i in sorted(linked):
        columns[rank[i]].append(i)
    near: dict[int, set[int]] = {i: set() for i in range(count)}
    for a, b, *_ in links:
        near[a].add(b)
        near[b].add(a)
    for step in range(4):  # barycentres, alternativement dans un sens et dans l'autre
        order = range(1, len(columns)) if step % 2 == 0 else range(len(columns) - 2, -1, -1)
        for c in order:
            side = columns[c - 1] if step % 2 == 0 else columns[c + 1]
            place = {i: n - (len(side) - 1) / 2 for n, i in enumerate(side)}
            own = {i: n - (len(columns[c]) - 1) / 2 for n, i in enumerate(columns[c])}

            def key(i, place=place, own=own):
                known = [place[j] for j in near[i] if j in place]
                return sum(known) / len(known) if known else own[i]
            columns[c].sort(key=key)
    for i in range(count):
        if i not in linked:
            min(columns, key=len).append(i)
    return [c for c in columns if c]


def fold(columns: list, bands: int) -> list[list]:
    per = -(-len(columns) // bands)
    return [columns[i:i + per] for i in range(0, len(columns), per)]


def place(children: list[dict], bands: list[list[list[int]]], links: list[tuple], gap: dict) -> tuple[float, float]:
    """Pose les enfants : des rangées (bands) de colonnes de formes ; rend la largeur et la hauteur occupées."""
    spot = {i: (b, c) for b, band in enumerate(bands) for c, column in enumerate(band) for i in column}
    count = max(len(band) for band in bands)
    # Colonnes alignées d'une rangée à l'autre, sauf entre groupes, de largeurs trop différentes.
    aligned = not any(child.get("children") for child in children)
    widths = [[max(children[i]["w"] for i in column) for column in band] for band in bands]
    gutters = [[gap["x"]] * count for _ in bands]
    for a, b, label in links:
        (ba, ca), (bb, cb) = spot[a], spot[b]
        if ba == bb and abs(ca - cb) == 1:  # le libellé tient entre les deux colonnes
            gutters[ba][min(ca, cb)] = max(gutters[ba][min(ca, cb)], min(label + 40, 260))
    if aligned:
        common = [max((w[c] for w in widths if c < len(w)), default=0) for c in range(count)]
        widths = [common[:len(w)] for w in widths]
        gutters = [[max(g[c] for g in gutters) for c in range(count)]] * len(bands)
    y = right = 0.0
    for b, band in enumerate(bands):
        heights = [sum(children[i]["h"] for i in column) + gap["y"] * (len(column) - 1) for column in band]
        # Une forme seule dans sa colonne s'aligne sur le point d'attache des flèches (`mid` : milieu de l'icône).
        mids = [children[column[0]].get("mid", heights[c] / 2) if len(column) == 1 else heights[c] / 2
                for c, column in enumerate(band)]
        x, tall = 0.0, max(mids) + max(h - m for h, m in zip(heights, mids))
        for c, column in enumerate(band):
            top = y + (max(mids) - mids[c] if links or len(column) == 1 == max(map(len, band)) else 0)
            for i in column:
                child = children[i]
                child["x"], child["y"] = x + (widths[b][c] - child["w"]) / 2, top
                top += child["h"] + gap["y"]
            x += widths[b][c] + (gutters[b][c] if c < len(band) - 1 else 0)
        right = max(right, x)
        y += tall + gap["band"]
    return right, y - gap["band"]


def _level(children: list[dict], flows: list[tuple], gap: dict, limit: float, layout: str | None,
           wrap: int | None, inner: bool = False) -> tuple[float, float]:
    """Range les enfants d'un niveau (leurs propres enfants d'abord) ; rend la taille occupée."""
    for child in children:
        if child.get("children"):
            pad, header = child.get("pad", 24), child.get("header", 38)
            w, h = _level(child["children"], flows, gap, limit - 2 * pad, child.get("layout"), child.get("wrap"),
                          True)
            child["w"], child["h"] = max(w + 2 * pad, child.get("min_w", 0)), h + header + pad
            shift = (child["w"] - w) / 2
            for item in child["children"]:
                item["x"], item["y"] = item["x"] + shift, item["y"] + header
    if not children:
        return 0.0, 0.0
    links = lifted(children, flows)
    every = list(range(len(children)))
    if layout == "column":
        return place(children, [[every]], links, gap)
    if wrap or layout == "row":
        per = wrap or len(children)
        return place(children, [[[i] for i in every[s:s + per]] for s in range(0, len(every), per)], links, gap)
    if links:
        columns = ranks(len(children), links)
    else:  # sans flux entre elles : empilées par STACK dans un groupe, à la suite sur la page
        columns = [every[s:s + STACK] for s in range(0, len(every), STACK)] if inner else [[i] for i in every]
    size = (0.0, 0.0)
    for bands in range(1, len(columns) + 1):
        if bands > 1 and len(fold(columns, bands)) == len(fold(columns, bands - 1)):
            continue
        size = place(children, fold(columns, bands), links, gap)
        if size[0] <= limit:
            break
    return size


def arrange(boxes: list[dict], flows: list[tuple], gap: dict, layout: str | None = None,
            wrap: int | None = None) -> tuple[float, float]:
    """Place toute la page ; flows : (départ, arrivée, largeur du libellé) ; gap : x, y, band en pixels.

    Essaie des largeurs de plus en plus étroites si la page est étalée, et garde
    celle qui donne les proportions les plus proches d'un écran."""
    best = None
    for limit in LIMITS:
        w, h = _level(boxes, flows, gap, limit, layout, wrap)
        ratio = w / (h + TITLE_BAND)
        if leaves(boxes) <= FEW or (best is None and ratio <= MAX_RATIO):
            return w, h
        away = abs(math.log(max(ratio, 0.01) / TARGET))
        if best is None or away < best[0]:
            best = (away, limit)
    return _level(boxes, flows, gap, best[1], layout, wrap)


def stretched(w: float, h: float, count: int) -> bool:
    """Un schéma de count formes est-il étalé sur une ligne ou sur une colonne ?"""
    return count > FEW and (w > STRETCHED * max(h, 1) or h > STRETCHED * max(w, 1))


# --- tracé des flèches -------------------------------------------------------

MARGIN = 14          # distance entre une flèche et les formes qu'elle contourne
BEND, CROSS = 60, 150               # coûts : un coude, un croisement
FACING = 150                        # arriver là où une autre flèche part : on croirait une flèche double
SHARE, TITLE, FOREIGN = 6, 4, 2     # par pixel : partagé, sous un titre, dans un groupe étranger au flux
# Sens de lecture : on sort par la droite, on entre par la gauche ; l'inverse gêne la flèche d'en face.
LEAVE = {"right": 0, "top": 25, "bottom": 25, "left": 90}
ENTER = {"left": 0, "top": 25, "bottom": 25, "right": 90}
SIDES = {"right": (1, 0), "left": (-1, 0), "bottom": (0, 1), "top": (0, -1)}


def _ports(shape: dict) -> dict[str, tuple]:
    x, y, w, h = shape["rect"]
    ports = {"right": (x + w, y + h / 2), "left": (x, y + h / 2), "top": (x + w / 2, y), "bottom": (x + w / 2, y + h)}
    if shape.get("label_below"):
        del ports["bottom"]  # la flèche traverserait le libellé, sous l'icône
    return ports


def route(shapes: dict[str, dict], flows: list[tuple[str, str]], titles: list[tuple] = (),
          labels: list[tuple] = ()) -> list[dict | None]:
    """Trace les flux dans l'ordre donné. shapes : id -> `rect` (forme dessinée), `area` (avec son libellé, ce que
    les autres flèches contournent), `group` (vrai : cadre que les flèches traversent), `label_below`.
    titles : rectangles à éviter si possible (titres des groupes) ; labels : taille (w, h) du libellé de chaque flux.

    Rend pour chaque flux `exit` et `entry` (côtés), `points` (coudes) et `label` (place du libellé sur la flèche,
    de -1 au départ à 1 à l'arrivée, comme draw.io, et `at`, son centre), ou None si le tracé est laissé à draw.io."""
    frames = {i: s["rect"] for i, s in shapes.items() if s.get("group")}
    solid = {i: s.get("area") or s["rect"] for i, s in shapes.items() if not s.get("group")}
    used_h: list[tuple] = []  # segments déjà tracés : (y, x1, x2, départ, arrivée)
    used_v: list[tuple] = []
    results: list[dict | None] = [None] * len(flows)
    paths: dict[int, list] = {}
    doors: set[tuple] = set()  # côtés déjà pris : (forme, côté, départ ou arrivée)

    def length(k):
        (ax, ay, aw, ah), (bx, by, bw, bh) = shapes[flows[k][0]]["rect"], shapes[flows[k][1]]["rect"]
        return abs(ax + aw / 2 - bx - bw / 2) + abs(ay + ah / 2 - by - bh / 2)
    # Les flux les plus courts d'abord : ils restent droits, les longs les contournent.
    for k in sorted((k for k, (a, b) in enumerate(flows) if a != b), key=length):
        # Un groupe étranger au flux se contourne si possible ; un titre de groupe aussi.
        ends = [shapes[i]["rect"] for i in flows[k]]
        costly = [(rect, TITLE) for rect in titles] + [
            (rect, FOREIGN) for i, rect in frames.items() if i not in flows[k] and not any(_holds(rect, e) for e in ends)]
        found = _trace(shapes, solid, flows[k], costly, used_h, used_v, doors)
        if found is None:
            continue
        results[k], path = found
        paths[k] = path
        doors |= {(flows[k][0], results[k]["exit"], "exit"), (flows[k][1], results[k]["entry"], "entry")}
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            if y1 == y2:
                used_h.append((y1, min(x1, x2), max(x1, x2), *flows[k]))
            else:
                used_v.append((x1, min(y1, y2), max(y1, y2), *flows[k]))
    _labels(results, paths, labels, list(solid.values()), titles)
    return results


def _labels(results: list, paths: dict, labels: list[tuple], areas: list, titles: list[tuple]) -> None:
    """Place chaque libellé sur sa flèche, là où il ne couvre ni une forme, ni un autre libellé, ni une autre flèche."""
    taken: list[tuple] = []

    def cover(a, b):
        return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * \
            max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    segments = {k: [(min(x1, x2) - 1, min(y1, y2) - 1, abs(x2 - x1) + 2, abs(y2 - y1) + 2)
                    for (x1, y1), (x2, y2) in zip(path, path[1:])] for k, path in paths.items()}
    for k, path in paths.items():
        w, h = labels[k] if k < len(labels) else (0, 0)
        total = sum(abs(x2 - x1) + abs(y2 - y1) for (x1, y1), (x2, y2) in zip(path, path[1:]))
        best = None
        for part in range(5, 96, 5) if w and total else ():
            along = left = total * part / 100
            for (x1, y1), (x2, y2) in zip(path, path[1:]):
                size = abs(x2 - x1) + abs(y2 - y1)
                if left <= size:
                    break
                left -= size
            share = left / size if size else 0
            cx, cy = x1 + (x2 - x1) * share, y1 + (y2 - y1) * share
            rect = (cx - w / 2 - 2, cy - h / 2, w + 4, h)
            cost = abs(part - 50) * w * h / 400
            cost += 5 * sum(cover(rect, other) for other in (*areas, *taken, *titles))
            cost += 8 * sum(cover(rect, s) for n, lines in segments.items() if n != k for s in lines)
            if best is None or cost < best[0]:
                best = (cost, 2 * along / total - 1, (cx, cy), rect)
        if best:
            results[k]["label"], results[k]["at"] = round(best[1], 2), best[2]
            taken.append(best[3])


def _holds(outer: tuple, inner: tuple) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and \
        inner[0] + inner[2] <= outer[0] + outer[2] and inner[1] + inner[3] <= outer[1] + outer[3]


def _trace(shapes, solid, flow, costly, used_h, used_v, doors):
    source, target = flow
    starts, ends = _ports(shapes[source]), _ports(shapes[target])
    # Deux points presque en face : la même ligne, sans coude.
    for axis in (0, 1):
        for side, point in ends.items():
            close = [p[axis] for p in starts.values() if abs(p[axis] - point[axis]) < 3]
            if close:
                ends[side] = point = tuple(close[0] if n == axis else v for n, v in enumerate(point))
    (ax, ay, aw, ah), (bx, by, bw, bh) = shapes[source]["rect"], shapes[target]["rect"]
    xs = {p[0] for p in (*starts.values(), *ends.values())}
    ys = {p[1] for p in (*starts.values(), *ends.values())}
    areas = list(solid.values()) + [s["rect"] for s in shapes.values() if s.get("group")]
    for x, y, w, h in areas:
        for offset in (MARGIN, MARGIN + 10):
            xs |= {x - offset, x + w + offset}
            ys |= {y - offset, y + h + offset}
    middle_x = (ax + aw + bx) / 2 if bx >= ax + aw else (bx + bw + ax) / 2
    middle_y = (ay + ah + by) / 2 if by >= ay + ah else (by + bh + ay) / 2
    xs, ys = sorted(xs | {middle_x}), sorted(ys | {middle_y})
    col, row = {x: i for i, x in enumerate(xs)}, {y: i for i, y in enumerate(ys)}

    def step(x1, y1, x2, y2):
        """Coût du segment entre deux points voisins de la grille ; None s'il traverse une forme."""
        left, right, top, bottom = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
        for name, (x, y, w, h) in solid.items():
            if left < x + w and right > x and top < y + h and bottom > y:
                if name not in (source, target):
                    return None
                rx, ry, rw, rh = shapes[name]["rect"]  # sa propre icône non plus, mais les abords de son libellé
                if left < rx + rw and right > rx and top < ry + rh and bottom > ry:
                    return None
        cost = (right - left) + (bottom - top)
        for (x, y, w, h), price in costly:
            if left < x + w and right > x and top < y + h and bottom > y:
                cost += price * (right - left + bottom - top)
        same, other = (used_h, used_v) if top == bottom else (used_v, used_h)
        at, low, high = (top, left, right) if top == bottom else (left, top, bottom)
        for line, a, b, s, t in same:
            if abs(line - at) < 8 and a < high and b > low and s != source and t != target:
                cost += SHARE * (min(b, high) - max(a, low))
        for line, a, b, s, t in other:
            if low < line <= high and a < at < b and s != source and t != target:
                cost += CROSS
        return cost

    goals = {(col[p[0]], row[p[1]]): side for side, p in ends.items()}
    heap, best, back = [], {}, {}
    for side, (x, y) in starts.items():
        state = (col[x], row[y], *SIDES[side])
        best[state] = LEAVE[side] + (FACING if (source, side, "entry") in doors else 0)
        heapq.heappush(heap, (best[state], state))
    costs: dict = {}
    done = None
    while heap:
        cost, state = heapq.heappop(heap)
        if cost > best.get(state, float("inf")):
            continue
        i, j, dx, dy = state
        if (i, j) == (-1, -1):
            done = state
            break
        side = goals.get((i, j))
        if side and (dx, dy) == (-SIDES[side][0], -SIDES[side][1]):
            final = (-1, -1, 0, 0)
            total = cost + ENTER[side] + (FACING if (target, side, "exit") in doors else 0)
            if total < best.get(final, float("inf")):
                best[final], back[final] = total, state
                heapq.heappush(heap, (total, final))
            continue
        for nx, ny in SIDES.values():
            if (nx, ny) == (-dx, -dy) or (state not in back and (nx, ny) != (dx, dy)):
                continue  # pas de demi-tour ; une flèche quitte sa forme tout droit
            ni, nj = i + nx, j + ny
            if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                continue
            edge = (min(i, ni), min(j, nj), nx != 0)
            if edge not in costs:
                costs[edge] = step(xs[i], ys[j], xs[ni], ys[nj])
            if costs[edge] is None:
                continue
            total, nxt = cost + costs[edge] + (BEND if (nx, ny) != (dx, dy) else 0), (ni, nj, nx, ny)
            if total < best.get(nxt, float("inf")):
                best[nxt], back[nxt] = total, state
                heapq.heappush(heap, (total, nxt))
    if done is None:
        return None
    states = []
    state = back[done]
    entry = goals[state[:2]]
    while state is not None:
        states.append(state)
        state = back.get(state)
    states.reverse()
    leave = next(side for side, move in SIDES.items() if move == states[0][2:])
    path = [(xs[i], ys[j]) for i, j, _, _ in states]
    bends = [p for a, p, b in zip(path, path[1:], path[2:]) if not (a[0] == p[0] == b[0] or a[1] == p[1] == b[1])]
    return {"exit": leave, "entry": entry, "points": bends}, [path[0], *bends, path[-1]]


ANCHORS = {"right": "X=1;{0}Y=0.5;", "left": "X=0;{0}Y=0.5;", "top": "X=0.5;{0}Y=0;", "bottom": "X=0.5;{0}Y=1;"}


def anchors(way: dict) -> str:
    """Style draw.io des côtés de départ et d'arrivée."""
    return "".join(end + ANCHORS[way[end]].format(end) + f"{end}Dx=0;{end}Dy=0;" for end in ("exit", "entry"))


# --- descriptions par éléments (drawio_build.py, excalidraw_build.py) --------

CELL_W, CELL_H = 300, 180                       # pas de la grille row, col
ELEMENT_GAP = {"x": 100, "y": 60, "band": 90}
ZONE = {"pad": 30, "header": 44}


def wrap_text(text: str, width: int) -> str:
    """Coupe chaque ligne à width caractères au plus, sans couper les mots."""
    lines = []
    for source in text.split("\n"):
        line = ""
        for word in source.split(" "):
            if line and len(line) + 1 + len(word) > width:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        lines.append(line)
    return "\n".join(lines)


def _on_grid(item: dict) -> bool:
    return "row" in item or "col" in item


def _fixed(item: dict) -> bool:
    return "x" in item and "y" in item


def _origin(item: dict, w: float) -> tuple[float, float]:
    if _fixed(item):
        return float(item["x"]), float(item["y"])
    x, y = float(item.get("col", 0)) * CELL_W, float(item.get("row", 0)) * CELL_H
    return (x + (180 - w) / 2, y) if item.get("role") == "person" else (x, y)


def _holders(nodes: list[dict], sizes: dict, errors: list[str]) -> dict[str, str]:
    """Zone de chaque élément : champ `zone`, sinon le plus petit cadre dessiné qui contient son centre."""
    zones = {n["id"]: n for n in nodes if n.get("role") == "zone"}
    frames = {i: (*_origin(z, 0), float(z["w"]), float(z["h"])) for i, z in zones.items()
              if _fixed(z) and "w" in z and "h" in z}
    holder = {}
    for node in nodes:
        named = node.get("zone")
        if named is not None:
            if named not in zones:
                errors.append(f"{node['id']} : zone inconnue « {named} » (id d'un élément de rôle zone)")
            elif named != node["id"]:
                holder[node["id"]] = named
        elif _fixed(node) or _on_grid(node):
            w, h = sizes[node["id"]]
            x, y = _origin(node, w)
            around = [(fw * fh, i) for i, (fx, fy, fw, fh) in frames.items() if i != node["id"] and fw * fh > w * h
                      and fx <= x + w / 2 <= fx + fw and fy <= y + h / 2 <= fy + fh]
            if around:
                holder[node["id"]] = min(around)[1]
    for node in holder:
        seen, up = {node}, holder.get(node)
        while up:
            if up in seen:
                errors.append(f"{node} : zones imbriquées en boucle")
                return {}
            seen.add(up)
            up = holder.get(up)
    return holder


def place_elements(nodes: list[dict], links: list[tuple], sizes: dict[str, tuple], label_width,
                   errors: list[str]) -> tuple[dict[str, tuple], bool]:
    """Position (x, y, w, h) de chaque élément, et vrai si la mise en page est celle du script.

    Le script place tout dès qu'une forme n'a pas de position, ou si la grille donnée (row, col) étale le schéma
    sur une ligne ; sinon les positions sont gardées. Un cadre sans position entoure ses éléments.
    links : (départ, arrivée, largeur du libellé) ; label_width(node) : largeur du titre d'un cadre."""
    holder = _holders(nodes, sizes, errors)
    shapes = [n for n in nodes if n.get("role") not in ("zone", "note")]
    boxes = {n["id"]: (*_origin(n, sizes[n["id"]][0]), *sizes[n["id"]]) for n in nodes}
    auto = any(not _fixed(n) and not _on_grid(n) for n in shapes)
    if not auto and shapes and all(_on_grid(n) and not _fixed(n) for n in shapes):
        cells = [boxes[n["id"]] for n in shapes]
        auto = stretched(max(x + w for x, _, w, _ in cells) - min(x for x, *_ in cells),
                         max(y + h for _, y, _, h in cells) - min(y for _, y, *_ in cells), len(shapes))
    inside: dict = {}
    for node in nodes:
        inside.setdefault(holder.get(node["id"]), []).append(node)
    if auto:
        def tree(owner):
            found = []
            for node in inside.get(owner, []):
                w, h = sizes[node["id"]]
                box = {"id": node["id"], "w": w, "h": h}
                if "mid" in node:  # milieu de la forme dessinée, sans son libellé
                    box["mid"] = node["mid"]
                if node.get("role") == "zone" and inside.get(node["id"]):
                    box.update(ZONE, children=tree(node["id"]), min_w=label_width(node) + 30)
                found.append(box)
            return found
        top = tree(None)
        arrange(top, links, ELEMENT_GAP)

        def absolute(items, ax, ay):
            for box in items:
                x, y = ax + box["x"], ay + box["y"]
                boxes[box["id"]] = (x, y, box["w"], box["h"])
                absolute(box.get("children", []), x, y)
        absolute(top, 0.0, 0.0)
        return boxes, True

    def frame(node):
        """Cadre sans position : autour de ses éléments."""
        own = [frame(n) if n.get("role") == "zone" else boxes[n["id"]] for n in inside.get(node["id"], [])]
        if not _fixed(node) and own:
            left, top = min(b[0] for b in own) - ZONE["pad"], min(b[1] for b in own) - ZONE["header"]
            right = max(max(b[0] + b[2] for b in own) + ZONE["pad"], left + label_width(node) + 30)
            boxes[node["id"]] = (left, top, right - left, max(b[1] + b[3] for b in own) + ZONE["pad"] - top)
        return boxes[node["id"]]
    for node in nodes:
        if node.get("role") == "zone":
            frame(node)
    return boxes, False
