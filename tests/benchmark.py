# /// script
# requires-python = ">=3.10"
# ///
"""Banc d'essai : quel modèle suffit à chaque niveau de travail (simple, moyen, complexe) ?

Joue les mêmes cas d'agent (tests/agent-cases.json) avec plusieurs modèles et les compare en qualité, en coût et en
durée. Les cas et les modèles de chaque niveau sont dans tests/benchmark.json. Tout le run, sous-agents compris,
passe par le modèle essayé (CLAUDE_CODE_SUBAGENT_MODEL_FORCE). La qualité est la part de faits vérifiés sans modèle :
les contrôles du cas (il est allé au bout) et ceux de tests/bench_facts.py (pièges des documents, données à ne pas
inventer, points à signaler).

    uv run tests/benchmark.py                          plan : essais à lancer et coût estimé, rien n'est lancé
    uv run tests/benchmark.py run --max-usd 25         lance, et s'arrête avant de dépasser ce montant
    uv run tests/benchmark.py report                   compare les essais déjà faits et conclut, niveau par niveau
    uv run tests/benchmark.py rescore --keep DOSSIER   note à nouveau les livrables gardés, sans rien relancer
    options : --level moyen[,complexe]  --only CAS[,CAS]  --models haiku,sonnet  --repeat 3  --jobs 4

Chaque essai est écrit dans tests/benchmark.csv dès qu'il finit : un arrêt ne perd rien, et une relance ne joue que ce
qui manque pour le commit des skills (--again : tout rejouer). run --keep DOSSIER garde les livrables, pour les relire ou
corriger un fait puis rescore. Un essai coupé par une panne du service n'est pas noté : il se relance. Rien ne part ailleurs que chez le modèle de Claude
Code ; un essai coûte de l'argent ou des limites d'usage. Conclusion d'un niveau : le modèle le moins cher dont la
qualité moyenne est à moins de 0,03 du meilleur, sans cas à plus de 0,15 de lui ni erreur
répétée (fait manqué au moins une fois sur deux) que le meilleur ne répète pas : une moyenne la cacherait. Outil du
dépôt : bilan en texte.
"""

import argparse
import concurrent.futures
import csv
import datetime
import json
import statistics
import sys
import threading
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
import bench_facts  # noqa: E402
import cost  # noqa: E402
import judge  # noqa: E402

CSV = TESTS / "benchmark.csv"
COLUMNS = ["date", "commit", "level", "case", "model", "ok", "score", "missed", "turns", "cost_usd", "duration_s", "models"]
CLOSE, WORST = 0.03, 0.15


def config() -> dict:
    return json.loads((TESTS / "benchmark.json").read_text(encoding="utf-8"))


def read() -> list[dict]:
    if not CSV.exists():
        return []
    with open(CSV, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write(row: dict) -> None:
    new = not CSV.exists()
    with open(CSV, "a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow(row)


def select(conf: dict, args) -> list[tuple[str, str, str]]:
    """(niveau, cas, modèle) demandés."""
    levels = args.level.split(",") if args.level else list(conf["levels"])
    only = set(args.only.split(",")) if args.only else None
    models = args.models.split(",") if args.models else None
    wrong = [f"niveau {x}" for x in levels if x not in conf["levels"]] + [f"modèle {m}" for m in models or [] if m not in conf["models"]]
    known = {c for level in conf["levels"].values() for c in level["cases"]}
    wrong += [f"cas {c}" for c in sorted((only or set()) - known)]
    if wrong:
        raise SystemExit(f"inconnu dans benchmark.json : {', '.join(wrong)}")
    return [(level, case, model) for level in levels for case in conf["levels"][level]["cases"] if only is None or case in only
            for model in models or conf["levels"][level]["models"]]


def estimate(conf: dict, case: str, model: str, rows: list[dict]) -> float:
    """Coût attendu d'un essai : sa médiane s'il a déjà tourné, sinon celle de costs.csv ramenée au prix du modèle."""
    seen = [float(r["cost_usd"]) for r in rows if r["case"] == case and r["model"] == model and r["cost_usd"]]
    if seen:
        return statistics.median(seen)
    price = {m: v["price"][0] for m, v in conf["models"].items()}
    found = []
    for r in cost.read_rows():
        if r["case"] != case or r["ok"] != "True" or not r["cost_usd"]:
            continue
        used = r["models"].split("=")[0].split()[0] if r["models"] else r["model"]
        if used in price:
            found.append(float(r["cost_usd"]) * price[model] / price[used])
    return statistics.median(found[-5:]) if found else 0.3 * price[model] / price["sonnet"]


class Outage(Exception):
    """Essai coupé par une panne (service, délai) : dépense comptée, rien à noter."""

    def __init__(self, message: str, usd: float | None):
        super().__init__(message)
        self.usd = usd


def grade(case: dict, folder: Path) -> dict:
    """{score, missed} d'un livrable : contrôles du cas et faits de bench_facts.py."""
    checks = {f"contrôle {i + 1} ({c['check']['file']})": c["ok"] for i, c in enumerate(judge.run_checks(case, folder))}
    result = {**checks, **bench_facts.facts(case["id"], folder)}
    return {"score": round(sum(result.values()) / len(result), 3), "missed": " ; ".join(k for k, v in result.items() if not v)}


def attempt(conf: dict, cases: dict, level: str, case_id: str, model: str, commit: str, keep: Path | None) -> dict:
    """Un essai : le cas joué, tout au modèle essayé, puis noté fait par fait."""
    name = conf["models"][model]["id"]
    case = dict(cases[case_id])
    case["env"] = {**case.get("env", {}), "CLAUDE_CODE_SUBAGENT_MODEL": name, "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"}
    row = cost.run_case(case, name, True, "none")[-1]
    folder = Path(row["work"])
    try:
        said = (folder / "claude-result.txt").read_text(encoding="utf-8")
        if not row["turns"] or (not row["ok"] and said.startswith("API Error")):
            raise Outage(said[:200], row["cost_usd"] or None)
        result = {"date": datetime.datetime.now().isoformat(timespec="microseconds"), "commit": commit, "level": level,
                  "case": case_id, "model": model, "ok": row["ok"], **grade(case, folder), "turns": row["turns"],
                  "cost_usd": row["cost_usd"], "duration_s": row["duration_s"], "models": row["models"]}
        if keep:
            cost.shutil.copytree(folder, keep / kept_name(result), symlinks=True)
        return result
    finally:
        cost.shutil.rmtree(folder, ignore_errors=True)


def kept_name(row: dict) -> str:
    return f"{row['case']}--{row['model']}--{row['date'].replace(':', '')}"


def rescore(rows: list[dict], keep: Path, cases: dict) -> int:
    """Notes refaites depuis les livrables gardés ; les autres lignes ne changent pas."""
    changed = 0
    for row in rows:
        folder = keep / kept_name(row)
        if folder.is_dir():
            new = grade(cases[row["case"]], folder)
            if float(row["score"]) != new["score"] or row["missed"] != new["missed"]:
                print(f"{row['case']:26} {row['model']:7} {row['score']} -> {new['score']}  {new['missed']}")
                changed += 1
            row.update(new)
    with open(CSV, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{changed} notes changées")
    return 0


def runs_left(wanted: list, rows: list[dict], repeat: int, commit: str, again: bool) -> list[tuple[str, str, str]]:
    done: dict = {}
    for r in rows:
        if r["commit"] == commit and not again:
            done[(r["case"], r["model"])] = done.get((r["case"], r["model"]), 0) + 1
    # Une passe complète après l'autre : arrêté par le plafond, le banc garde des essais comparables.
    return [w for turn in range(repeat) for w in wanted if done.get((w[1], w[2]), 0) <= turn]


def plan(conf: dict, todo: list, rows: list[dict]) -> float:
    total = 0.0
    for level in conf["levels"]:
        for model in conf["models"]:
            mine = [estimate(conf, c, m, rows) for lv, c, m in todo if lv == level and m == model]
            if mine:
                total += sum(mine)
                print(f"  {level:9} {model:7} {len(mine):>3} essais  {sum(mine):>6.2f} $")
    print(f"{len(todo)} essais à lancer, environ {total:.0f} $ (estimation à ±30 %)")
    return total


def load_cases() -> dict:
    return {c["id"]: c for c in json.loads((TESTS / "agent-cases.json").read_text(encoding="utf-8"))["cases"]}


def run(conf: dict, todo: list, args, commit: str) -> int:
    if args.max_usd is None:
        print("--max-usd attendu : montant à ne pas dépasser", file=sys.stderr)
        return 1
    if not cost.shutil.which("claude"):
        print("Commande claude introuvable : installez Claude Code.", file=sys.stderr)
        return 1
    cases, keep = load_cases(), Path(args.keep).resolve() if args.keep else None
    lock, spent, failed, skipped = threading.Lock(), [0.0], [], []
    booked = [0.0]   # coût attendu des essais en cours : le plafond tient aussi avec --jobs

    def one(item) -> None:
        level, case, model = item
        guess = estimate(conf, case, model, before)
        with lock:
            if spent[0] + booked[0] + guess > args.max_usd:
                skipped.append(item)
                return
            booked[0] += guess
        row, lost = None, 0.0
        try:
            row = attempt(conf, cases, level, case, model, commit, keep)
        except Exception as error:  # un essai perdu n'arrête pas les autres
            lost = getattr(error, "usd", None) or guess  # coût inconnu : l'estimation, pour tenir le plafond
            failed.append(f"{case} ({model}) : {type(error).__name__} {error}"[:300])
        with lock:
            booked[0] -= guess
            spent[0] += lost
            if row:
                spent[0] += float(row["cost_usd"] or 0)
                write(row)
                print(f"{case:26} {model:7} qualité {row['score']:.2f}  {row['cost_usd']:.3f} $  {row['duration_s']} s"
                      + (f"  manque : {row['missed']}" if row["missed"] else ""), flush=True)
    before = read()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        list(pool.map(one, todo))
    print(f"\ndépensé {spent[0]:.2f} $" + (f" ; {len(skipped)} essais non lancés (plafond de {args.max_usd} $)" if skipped else ""))
    for line in failed:
        print(f"ÉCHEC {line}", file=sys.stderr)
    return 1 if failed else 0


def frequent(tries: list[dict]) -> set[str]:
    """Faits manqués au moins une fois sur deux par un modèle sur un cas."""
    missed = [r["missed"].split(" ; ") for r in tries if r["missed"]]
    return {f for t in missed for f in t if sum(f in m for m in missed) * 2 >= len(tries)}


def verdict(table: dict[str, dict]) -> str:
    """Conclusion d'un niveau ; table : {modèle: {quality, cost, cases: {cas: qualité}, often: faits manqués
    au moins une fois sur deux}}, du moins cher au plus cher."""
    if len(table) < 2:
        return "un seul modèle essayé : pas de conclusion"
    shared = set.intersection(*(set(t["cases"]) for t in table.values()))
    if any(set(t["cases"]) != shared for t in table.values()):
        return "essais incomplets : les modèles n'ont pas joué les mêmes cas, pas de conclusion"
    best = max(table, key=lambda m: table[m]["quality"])
    reasons = []
    for model, t in table.items():
        gaps = {c: table[best]["cases"][c] - q for c, q in t["cases"].items()}
        worst = max(gaps, key=gaps.get)
        if table[best]["quality"] - t["quality"] > CLOSE or gaps[worst] > WORST:
            reasons.append(f"{model} : qualité trop basse")
        elif repeated := sorted(t["often"] - table[best]["often"]):
            reasons.append(f"{model} répète une erreur que {best} évite ({' ; '.join(repeated)})")
        else:
            break
    if model != best:
        return f"{model} suffit ({best} fait à peine mieux)"
    return f"{best} suffit" if best == next(iter(table)) else f"{best} nécessaire, {', '.join(reasons)}"


def report(conf: dict, wanted: list, rows: list[dict], commit: str | None) -> int:
    last = {r["case"]: r["commit"] for r in rows}  # sans --commit : chaque cas à sa dernière version, pas de mélange avant et après une correction
    rows = [r for r in rows if commit or r["commit"] == last[r["case"]]]
    rows = [r for r in rows if (r["level"], r["case"], r["model"]) in set(wanted) and (commit is None or r["commit"] == commit)]
    if not rows:
        print("aucun essai dans tests/benchmark.csv : uv run tests/benchmark.py, puis run --max-usd MONTANT")
        return 1
    for level in conf["levels"]:
        mine = [r for r in rows if r["level"] == level]
        if not mine:
            continue
        table = {}
        print(f"\n## Niveau {level}\n\n| Modèle | Essais | Qualité moyenne | Pire essai | Coût d'une passe | Durée médiane |\n| --- | --- | --- | --- | --- | --- |")
        for model in conf["models"]:
            own = [r for r in mine if r["model"] == model]
            if not own:
                continue
            by_case: dict[str, list[dict]] = {}
            for r in own:
                by_case.setdefault(r["case"], []).append(r)
            quality = {c: statistics.mean(float(r["score"]) for r in rs) for c, rs in by_case.items()}
            price = sum(statistics.median(float(r["cost_usd"] or 0) for r in rs) for rs in by_case.values())
            table[model] = {"quality": statistics.mean(quality.values()), "cost": price, "cases": quality,
                            "often": {f"{c}, {f}" for c, rs in by_case.items() for f in frequent(rs)}}
            print(f"| {model} | {len(own)} | {table[model]['quality']:.2f} | {min(float(r['score']) for r in own):.2f} | {price:.2f} $ "
                  f"| {statistics.median(float(r['duration_s'] or 0) for r in own):.0f} s |")
        print("\n| Cas | " + " | ".join(table) + " | Manqué au moins une fois sur deux |\n| --- |" + " --- |" * (len(table) + 1))
        for case in conf["levels"][level]["cases"]:
            if not any(case in t["cases"] for t in table.values()):
                continue
            often = []
            for model in table:
                often += [f"{model} : {f}" for f in sorted(frequent([r for r in mine if r["case"] == case and r["model"] == model]))]
            print(f"| {case} | " + " | ".join(f"{t['cases'][case]:.2f}" if case in t["cases"] else "-" for t in table.values())
                  + f" | {' ; '.join(often) or '-'} |")
        print(f"\nConclusion : {verdict(table)}.")
    print("\nChanger le modèle d'un niveau : shared/models.json, puis uv run scripts/build.py.")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=["plan", "run", "report", "rescore"], default="plan")
    parser.add_argument("--level", help="niveaux, séparés par des virgules (défaut : tous)")
    parser.add_argument("--only", help="cas, séparés par des virgules")
    parser.add_argument("--models", help="modèles de benchmark.json, à la place de ceux du niveau")
    parser.add_argument("--repeat", type=int, default=3, help="essais par cas et par modèle (défaut : 3)")
    parser.add_argument("--jobs", type=int, default=4, help="essais lancés en même temps (défaut : 4)")
    parser.add_argument("--max-usd", type=float, help="run : montant à ne pas dépasser")
    parser.add_argument("--keep", metavar="DOSSIER", help="run : garder les livrables dans ce dossier ; rescore : où ils sont")
    parser.add_argument("--again", action="store_true", help="rejouer aussi ce qui l'a déjà été sur ce commit")
    parser.add_argument("--commit", help="commit des essais : à compléter (run), ou seuls lus par report (défaut : HEAD ; report : les derniers de chaque cas)")
    args = parser.parse_args()
    conf, rows = config(), read()
    wanted = select(conf, args)
    if args.command == "report":
        return report(conf, wanted, rows, args.commit)
    if args.command == "rescore":
        if not args.keep or not Path(args.keep).is_dir():
            print("--keep attendu : dossier des livrables gardés par run --keep", file=sys.stderr)
            return 1
        return rescore(rows, Path(args.keep).resolve(), load_cases())
    commit = args.commit or cost.commit()
    todo = runs_left(wanted, rows, args.repeat, commit, args.again)
    if args.command == "plan":
        plan(conf, todo, rows)
        return 0
    return run(conf, todo, args, commit)


if __name__ == "__main__":
    sys.exit(main())
