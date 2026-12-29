"""How far a small mistake spreads, and whether the risk score knows it beforehand.

    python scripts/mistake_accuracy.py --project codeatlas --count 500
    python scripts/mistake_accuracy.py --project networkx --count 160
    python scripts/mistake_accuracy.py --learn      only learns from the kept results

One small mistake at a time is planted in a copy of the project: a < that becomes <=, a
result that becomes None, a call that is left out. Then the project's own tests that run
this line are run. A mistake has spread when tests in several files notice it. That is
the truth that the risk score is held to. No model is asked.

What a mistake does depends on how many other files rely on the code. How exactly is learned from
CodeAtlas: two numbers, in backend/codeatlas/accuracy/planted.json. Each file is scored
with what was learned from the others. From networkx nothing is learned, so it shows
whether the numbers hold elsewhere. The code of projects that somebody indexes in
CodeAtlas is never run.
"""

import argparse
import ast
import importlib.util
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from queue import Queue

from codeatlas.accuracy import HERE as SAVED
from codeatlas.analysis.intel import files_of, impact, network
from codeatlas.indexing.engine import index

ROOT = Path(__file__).resolve().parent.parent
KEPT = Path(__file__).resolve().parent / "mistake_accuracy.json"
LEFT_OUT = shutil.ignore_patterns(
    "__pycache__",
    "node_modules",
    ".venv",
    ".git",
    "dist",
    "demo",
    ".codeatlas",
    ".env*",
)
# Tests in so many files have to notice a mistake before it counts as spread.
SEVERAL = 2
FOLDS = 8
# How many other files rely on the code, in three groups of about the same size.
GROUPS = ((0, "0 to 3"), (4, "4 to 9"), (10, "10 or more"))
SWAPS = {
    ast.Lt: ("<", "<="),
    ast.LtE: ("<=", "<"),
    ast.Gt: (">", ">="),
    ast.GtE: (">=", ">"),
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.In: ("in", "not in"),
    ast.NotIn: ("not in", "in"),
    ast.Is: ("is", "is not"),
    ast.IsNot: ("is not", "is"),
    ast.Add: ("+", "-"),
    ast.Sub: ("-", "+"),
    ast.Mult: ("*", "/"),
    ast.Div: ("/", "*"),
    ast.And: ("and", "or"),
    ast.Or: ("or", "and"),
}
# Notes which lines each test file runs, so that only those tests are run again.
PLUGIN = """
import json, os, sys
watch, home = sys.monitoring, os.path.realpath(os.environ["HOME_OF"]) + "/"
seen, every, failed = set(), {}, []
watch.use_tool_id(3, "lines")
def line(code, n):
    if (code.co_filename or "").startswith(home) and "/tests/" not in code.co_filename:
        seen.add((code.co_filename[len(home):], n))
    return watch.DISABLE
watch.register_callback(3, watch.events.LINE, line)
watch.set_events(3, watch.events.LINE)
def pytest_runtest_logstart(nodeid, location):
    seen.clear()
    watch.restart_events()
def pytest_runtest_logfinish(nodeid, location):
    every.setdefault(nodeid.split("::")[0], set()).update(seen)
def pytest_runtest_logreport(report):
    if report.failed:
        failed.append(report.nodeid)
def pytest_sessionfinish(session):
    said = {"lines": {k: sorted(v) for k, v in every.items()}, "failed": failed}
    said["tests"] = session.testscollected
    open(os.environ["LINES"], "w").write(json.dumps(said))
"""


def mistakes(source):
    """Each function with the small mistakes that fit in it: (line, kind, text)."""
    raw, starts = source.encode(), [0]
    for row in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(row))

    def place(n):
        return (
            starts[n.lineno - 1] + n.col_offset,
            starts[n.end_lineno - 1] + n.end_col_offset,
        )

    def put(a, b, new):
        return (raw[:a] + new.encode() + raw[b:]).decode()

    def between(left, right, op):
        old, new = SWAPS[type(op)]
        a, b = place(left)[1], place(right)[0]
        gap = raw[a:b].decode()
        if gap.count(old) != 1:
            return None
        a += gap.index(old)
        return put(a, a + len(old), new)

    def own(fn):
        queue = list(fn.body)
        while queue:
            n = queue.pop()
            yield n
            inner = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            queue += [c for c in ast.iter_child_nodes(n) if not isinstance(c, inner)]

    def planted(n):
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            return "comparison", between(n.left, n.comparators[0], n.ops[0])
        if isinstance(n, ast.BinOp) and type(n.op) in SWAPS:
            return "arithmetic", between(n.left, n.right, n.op)
        if isinstance(n, ast.BoolOp) and len(n.values) == 2:
            return "condition", between(*n.values, n.op)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return "condition", put(place(n)[0], place(n.operand)[0], "")
        if isinstance(n, ast.Constant) and type(n.value) in (int, bool):
            other = not n.value if type(n.value) is bool else n.value + 1
            return "value", put(*place(n), str(other))
        if isinstance(n, ast.Return) and n.value and ast.unparse(n.value) != "None":
            return "result", put(*place(n.value), "None")
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call):
            return "call left out", put(*place(n), "pass")
        return "", None

    for fn in ast.walk(ast.parse(source)):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found = [(getattr(n, "lineno", 0), *planted(n)) for n in own(fn)]
            found = [m for m in found if m[2]]
            if found:
                yield fn, found


def tests(folder, home, path, files, limit, **more):
    """Runs test files of a copy, without anything of this computer's own settings."""
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(home),
        "PYTHONPATH": str(path),
        "PYTHONDONTWRITEBYTECODE": "1",
        **more,
    }
    ask = ["-m", "pytest", "-q", "--tb=no", "-rfE", "-p", "no:cacheprovider"]
    ask += ["-p", "lines_of_tests"] if more else []
    return subprocess.run(
        [sys.executable, *ask, *files],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        timeout=limit,
        check=False,
    ).stdout


def trial(project, count, workers, seed):
    """Plants the mistakes and says, for each, in how many test files it was noticed."""
    work = Path(tempfile.mkdtemp(prefix="mistakes-"))
    base, home = work / "base", work / "home"
    home.mkdir()
    if project == "codeatlas":
        shutil.copytree(ROOT, base, ignore=LEFT_OUT)
        inside, code, asked = "backend", "backend/codeatlas/", ["backend/tests"]
    else:
        origin = Path(importlib.util.find_spec(project).origin).parent
        shutil.copytree(origin, base / project, ignore=LEFT_OUT)
        inside, code, asked = ".", project + "/", [project]
    (work / "lines_of_tests.py").write_text(PLUGIN)
    more = {"HOME_OF": str(base), "LINES": str(work / "lines.json")}
    tests(base, home, f"{base / inside}:{work}", asked, 1800, **more)
    seen = json.loads((work / "lines.json").read_text())
    runs = {}
    for file, lines in seen["lines"].items():
        for at in lines:
            runs.setdefault(tuple(at), set()).add(file)
    pick, pool = random.Random(seed), []
    for path in sorted({p for p, _ in runs if p.startswith(code)}):
        for fn, found in mistakes((base / path).read_text()):
            found = [m for m in found if (path, m[0]) in runs]
            if found:
                pool.append((path, fn.name, fn.lineno, found))
    pick.shuffle(pool)
    todo = [(*spot, pick.choice(found)) for *spot, found in pool[:count]]
    free = Queue()
    for i in range(workers):
        shutil.copytree(base, work / f"copy{i}")
        free.put(work / f"copy{i}")

    def one(job):
        path, name, line, (at, kind, text) = job
        copy = free.get()
        try:
            (copy / path).write_text(text)
            files = sorted(runs[path, at])
            said = tests(copy, home, copy / inside, files, 60)
            if not re.search(r"\d+ (?:passed|failed|error)", said):
                raise RuntimeError(said[-500:])
            failed = set(re.findall(r"^(?:FAILED|ERROR) (\S+)", said, re.MULTILINE))
            noticed = {f.split("::")[0] for f in failed - set(seen["failed"])}
        except subprocess.TimeoutExpired:
            return None  # it never ends, which says nothing about who notices it
        finally:
            shutil.copyfile(base / path, copy / path)
            free.put(copy)
        row = {"path": path, "name": name, "line": line, "kind": kind}
        return {**row, "noticed": len(noticed)}

    with ThreadPoolExecutor(workers) as pool:
        done = list(pool.map(one, todo))
    rows = counted(base, [r for r in done if r])
    shutil.rmtree(work)
    return {"tests": seen["tests"], "endless": done.count(None), "rows": rows}


def counted(folder, rows):
    """Adds how many files rely on the code of each mistake, from the map of CodeAtlas."""
    g = index(folder, persist=False)
    net = network(g)
    places = {(n.path, n.name, n.start_line): n for n in g.nodes.values()}
    found = []
    for r in rows:
        n = places.get((r["path"], r["name"], r["line"]))
        if n:
            files = files_of(g, net, [n.id], impact(g, [n.id], net, False).affected)
            found.append({**r, "files": len(files)})
    return found


def learn(rows):
    """The two numbers that make what was seen most likely, by Newton's method."""
    start = slope = 0.0
    for _ in range(50):
        a = b = aa = ab = bb = 0.0
        for r in rows:
            x = math.log1p(r["files"])
            p = 1 / (1 + math.exp(-(start + slope * x)))
            off, w = (r["noticed"] >= SEVERAL) - p, p * (1 - p)
            a, b = a + off, b + off * x
            aa, ab, bb = aa + w, ab + w * x, bb + w * x * x
        whole = aa * bb - ab * ab
        start += (bb * a - ab * b) / whole
        slope += (aa * b - ab * a) / whole
    return start, slope


def said(numbers, row):
    start, slope = numbers
    return 1 / (1 + math.exp(-(start + slope * math.log1p(row["files"]))))


def order(rows, scores):
    """How often a mistake that spread is rated above one that did not."""
    far = [s for r, s in zip(rows, scores, strict=True) if r["noticed"] >= SEVERAL]
    near = [s for r, s in zip(rows, scores, strict=True) if r["noticed"] < SEVERAL]
    right = sum((a > b) + (a == b) / 2 for a in far for b in near)
    return right / (len(far) * len(near))


def across(rows):
    """Scores each file with what was learned from the other files."""
    paths = sorted({r["path"] for r in rows})
    random.Random(1).shuffle(paths)
    fold = {p: i % FOLDS for i, p in enumerate(paths)}
    learned = [learn([r for r in rows if fold[r["path"]] != i]) for i in range(FOLDS)]
    return [said(learned[fold[r["path"]]], r) for r in rows]


def groups(rows, scores, sizes=GROUPS):
    found = []
    for i, (least, name) in enumerate(sizes):
        most = sizes[i + 1][0] if i + 1 < len(sizes) else math.inf
        here = [
            (r, s)
            for r, s in zip(rows, scores, strict=True)
            if least <= r["files"] < most
        ]
        if here:
            spread = sum(r["noticed"] >= SEVERAL for r, _ in here)
            found.append(
                {
                    "users": name,
                    "mistakes": len(here),
                    "spread": round(spread / len(here), 2),
                    "said": round(sum(s for _, s in here) / len(here), 2),
                }
            )
    return found


def summary(kept):
    own = kept["codeatlas"]["rows"]
    numbers = learn(own)
    trials = []
    for project, one in kept.items():
        rows, home = one["rows"], project == "codeatlas"
        # What the sum of points said that this score replaced. Only the first run has it.
        points = [r["points"] for r in rows if "points" in r]
        before = round(order(rows, points), 2) if len(points) == len(rows) else None
        scores = across(rows) if home else [said(numbers, r) for r in rows]
        trials.append(
            {
                "project": "CodeAtlas" if home else project,
                "unseen": not home,
                "files": len({r["path"] for r in rows}),
                "mistakes": len(rows),
                "spread": sum(r["noticed"] >= SEVERAL for r in rows),
                "before": before,
                "now": round(order(rows, scores), 2),
                "groups": groups(rows, scores),
            }
        )
    return {
        "measured_on": str(date.today()),
        "tests": kept["codeatlas"]["tests"],
        "start": round(numbers[0], 4),
        "slope": round(numbers[1], 4),
        "trials": trials,
    }


def main():
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("--project", choices=("codeatlas", "networkx"))
    ask.add_argument("--count", type=int, default=100)
    ask.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ask.add_argument("--seed", type=int, default=11)
    ask.add_argument("--learn", action="store_true")
    want = ask.parse_args()
    kept = json.loads(KEPT.read_text()) if KEPT.is_file() else {}
    if want.project:
        kept[want.project] = trial(want.project, want.count, want.workers, want.seed)
        KEPT.write_text(json.dumps(kept, indent=0) + "\n")
    if want.learn or want.project:
        found = summary(kept)
        # What cobol_accuracy.py learned stays as it is.
        old = json.loads((SAVED / "planted.json").read_text())
        found["cobol"] = old.get("cobol")
        (SAVED / "planted.json").write_text(json.dumps(found, indent=1) + "\n")
        print(json.dumps(found, indent=1))


if __name__ == "__main__":
    main()
