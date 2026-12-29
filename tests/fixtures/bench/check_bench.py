"""Banc d'essai des modèles (tests/benchmark.py, tests/bench_facts.py), sans modèle : Claude Code est simulé.

Chaque cas du banc existe, a ses faits et n'est qu'à un niveau ; un dossier vide n'obtient aucune note parfaite ; un
essai force le modèle des sous-agents et s'écrit aussitôt ; le plafond de dépense arrête les suivants ; une relance ne
rejoue pas ce qui est fait ; rédaction jugée à l'aveugle, dans les deux ordres, sans outil ; conclusion : le moins cher qui suffit, le meilleur s'il le faut, rien sans essais comparables.

Usage : python check_bench.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

TESTS = Path(sys.argv[1]).resolve().parent / "tests"
sys.path.insert(0, str(TESTS))
import bench_facts  # noqa: E402
import bench_writing  # noqa: E402
import benchmark  # noqa: E402

errors: list[str] = []
STUB = """#!/bin/sh
echo "$CLAUDE_CODE_SUBAGENT_MODEL_FORCE $CLAUDE_CODE_SUBAGENT_MODEL $*" >> "$BENCH_JOURNAL"
printf '{"result": "fait", "num_turns": 3, "total_cost_usd": 0.2, "duration_ms": 4000, "modelUsage": {"claude-haiku-5-5": {"costUSD": 0.2}}}'
"""


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def table(often=(), **models) -> dict:
    return {m: {"quality": sum(c) / len(c), "cost": 1, "cases": dict(enumerate(c)),
                "often": set(often) if m == "haiku" else set()} for m, c in models.items()}


def writing(temp: Path) -> None:
    """tests/bench_writing.py : deux livrables gardés, un juge simulé qui préfère toujours le premier texte."""
    keep, row = temp / "redaction", {"commit": "abc", "level": "moyen", "case": "solution-ia", "date": "2026-12-29T10:00:00.1"}
    rows = [{**row, "model": m} for m in ("haiku", "sonnet")]
    for r in rows:
        folder = keep / benchmark.kept_name(r)
        folder.mkdir(parents=True)
        (folder / "claude-result.txt").write_text("Écrit par Claude Haiku 5.5 dans /tmp/essai-haiku/ia.md", encoding="utf-8")
        (folder / "ia.md").write_text(f"# Dossier de {r['model'][:2]}", encoding="utf-8")
    note = {**{k: 5 for k in bench_writing.criteria()}, "defect": ""}
    answer = {"structured_output": {"texte1": note, "texte2": {**note, "clarte": 1, "defect": "« on verra » : vague"}}, "total_cost_usd": 0.1}
    (temp / "reponse.json").write_text(json.dumps(answer), encoding="utf-8")
    (temp / "bin" / "claude").write_text(f'#!/bin/sh\necho "$*" >> {temp}/juge.txt\ncat >> {temp}/juge.txt\ncat {temp}/reponse.json\n', encoding="utf-8")
    bench_writing.CSV, benchmark.read, out = temp / "redaction.csv", lambda: rows, io.StringIO()
    conf, args = benchmark.config(), argparse.Namespace(max_usd=1.0, jobs=1)
    found = bench_writing.groups(conf, keep, None, None)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = bench_writing.run(conf, bench_writing.left(found, [], 1), args)
        judged = bench_writing.read()
        bench_writing.report(conf, judged)
        refused = bench_writing.run(conf, bench_writing.left(found, [], 1), argparse.Namespace(max_usd=0.0, jobs=1))
    said = (temp / "juge.txt").read_text(encoding="utf-8")
    expect(f"rédaction : ordres non inversés ({judged})", code == 0 and [r["model"] for r in judged] == ["haiku", "sonnet", "sonnet", "haiku"])
    expect("rédaction : modèle ou chemin révélé au juge", "Haiku" not in said and "essai-haiku" not in said and "Écrit par le modèle" in said)
    expect("rédaction : juge avec des outils", "--tools  --disable-slash-commands" in said)
    expect("rédaction : comparaison rejouée", bench_writing.left(found, judged, 1) == [])
    expect("rédaction : préférence pour le premier texte prise pour une différence",
           "pas de différence nette" in out.getvalue() and "Écart moyen du juge sur un même texte : 0.80" in out.getvalue())
    expect("rédaction : plafond non tenu", refused == 0 and "2 comparaisons non lancées" in out.getvalue() and len(bench_writing.read()) == 4)
    expect("rédaction : écart net ignoré", bench_writing.verdict({"haiku": 3.0, "opus": 4.5}, 0.4) == "opus écrit mieux que haiku")


def check(temp: Path) -> None:
    conf = benchmark.config()
    cases = {c["id"] for c in json.loads((TESTS / "agent-cases.json").read_text(encoding="utf-8"))["cases"]}
    listed = [c for level in conf["levels"].values() for c in level["cases"]]
    expect("cas du banc inconnus de agent-cases.json", set(listed) <= cases)
    expect("cas répétés, ou sans faits", len(listed) == len(set(listed)) and set(listed) == set(bench_facts.FACTS))
    expect("cas de rédaction absents du banc", set(conf["writing"]["cases"]) <= set(listed) and conf["writing"]["judge"] in conf["models"])
    expect("modèle qui demande la conservation des données", not any("opus-5-6" in m["id"] or "fable" in m["id"] for m in conf["models"].values()))
    (temp / "vide").mkdir()
    for case in listed:
        found = bench_facts.facts(case, temp / "vide")
        expect(f"{case} : dossier vide noté {found}", sum(found.values()) * 3 <= len(found))

    stub, journal = temp / "bin", temp / "journal.txt"
    stub.mkdir()
    (stub / "claude").write_text(STUB, encoding="utf-8")
    (stub / "claude").chmod(0o755)
    os.environ.update(PATH=f"{stub}{os.pathsep}{os.environ['PATH']}", BENCH_JOURNAL=str(journal))
    benchmark.CSV = temp / "benchmark.csv"
    benchmark.estimate = lambda *_: 0.2
    args = argparse.Namespace(max_usd=0.45, jobs=2, keep=str(temp / "gardes"))
    wanted = [("simple", "publier-html", "haiku"), ("simple", "extraire-docx", "haiku")]
    todo = benchmark.runs_left(wanted, [], 2, "abc", False)
    expect(f"passes non enchaînées ({todo})", todo == wanted * 2)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = benchmark.run(conf, todo, args, "abc")
    rows = benchmark.read()
    calls = journal.read_text(encoding="utf-8").splitlines()
    expect(f"plafond non tenu ({len(rows)} essais)", len(rows) == 2 and "2 essais non lancés" in out.getvalue() and code == 0)
    expect(f"modèle non forcé ({calls[:1]})", bool(calls) and all(c.startswith("1 claude-haiku-5-5 ") and "--model claude-haiku-5-5" in c for c in calls))
    expect("essai sans livrable bien noté", all(float(r["score"]) < 0.5 and r["missed"] for r in rows))
    with contextlib.redirect_stdout(out):
        benchmark.rescore([{**r, "score": "0.9"} for r in rows], temp / "gardes", benchmark.load_cases())
    expect("livrables gardés non renotés", "2 notes changées" in out.getvalue() and benchmark.read() == rows)
    (stub / "claude").write_text("#!/bin/sh\nprintf '{\"is_error\": true, \"result\": \"API Error: 529\", \"num_turns\": 1}'\n", encoding="utf-8")
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = benchmark.run(conf, wanted[:1], args, "abc")
    expect("panne du service notée comme un échec du modèle", code == 1 and benchmark.read() == rows)
    expect("essai fait relancé", len(benchmark.runs_left(wanted, rows, 2, "abc", False)) == 2
           and len(benchmark.runs_left(wanted, rows, 2, "autre", False)) == 4)
    with contextlib.redirect_stdout(out):
        benchmark.report(conf, wanted, rows, None)
    expect("rapport sans les cas", "| extraire-docx |" in out.getvalue())

    expect("le moins cher qui suffit", benchmark.verdict(table(haiku=[1, 0.95], sonnet=[1, 1])).startswith("haiku suffit"))
    expect("écart moyen ignoré", benchmark.verdict(table(haiku=[0.9, 0.9], sonnet=[1, 1])).startswith("sonnet nécessaire"))
    expect("cas raté caché par la moyenne", benchmark.verdict(table(haiku=[0.8] + [1] * 19, sonnet=[1] * 20)).startswith("sonnet nécessaire"))
    found = benchmark.verdict(table(often=["cas 1, preuve inventée"], haiku=[1, 0.98], sonnet=[1, 1]))
    expect(f"erreur répétée cachée par la moyenne ({found})", found.startswith("sonnet nécessaire") and "preuve inventée" in found)
    expect("fait manqué une fois sur trois jugé fréquent", benchmark.frequent([{"missed": "a ; b"}, {"missed": "a"}, {"missed": ""}]) == {"a"})
    partial = table(haiku=[1, 1], sonnet=[1])
    expect("conclusion sur des cas différents", "incomplets" in benchmark.verdict(partial))
    writing(temp)


with tempfile.TemporaryDirectory(prefix="myskills-banc-") as name:
    check(Path(name))
print(json.dumps({"errors": errors, "warnings": []}, ensure_ascii=False))
sys.exit(1 if errors else 0)
