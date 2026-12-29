"""How far a small mistake spreads in a COBOL system, and what the risk score says of it.

    python scripts/cobol_accuracy.py --run      plants the mistakes, needs GnuCOBOL
    python scripts/cobol_accuracy.py --learn    only learns from the kept results

CardDemo has no tests. But its batch jobs can be run like in a bank at the end of a day,
see cobol_jobs.py, and what comes out of each job is known. One small mistake at a time
is planted in a copy: a > that becomes >=, an amount that is taken off and not added, a
line that is left out, a field in a shared record layout that is one place too short.
Then the jobs are run again. A mistake has spread when several jobs come out different.
That is what tests in several files are for scripts/mistake_accuracy.py.

The programs hand data to each other in files, so that is how a mistake travels. How many
other files rely on a spot is counted with them, see backend/codeatlas/analysis/handed.py.
Each program is scored with what was learned from the others. No model is asked.
"""

import argparse
import json
import os
import random
import re
import shutil
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from cobol_jobs import BATCH, JOBS, Endless, a_day, build, compiled, original, runnable
from codeatlas.accuracy import HERE as SAVED
from codeatlas.analysis.intel import CALLABLE, files_of, impact, network
from codeatlas.indexing import samples
from mistake_accuracy import groups, learn, order
from mistake_accuracy import said as rated

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "demo/carddemo/app"
KEPT = Path(__file__).resolve().parent / "cobol_accuracy.json"
# How many other files rely on the spot.
SIZES = ((0, "None"), (1, "1 to 3"), (4, "4 or more"))
NUMBER = re.compile(r"(?<![\w.'-])\d+(?![\w'.-]|\.\d)")


def mistakes(row):
    """The small mistakes that fit in one line of COBOL: (kind, the line with it)."""
    head, code = row[:7], row[7:72].rstrip()
    bare = re.sub(r"'[^']*'", lambda m: "'" + "_" * (len(m[0]) - 2) + "'", code)
    found = []

    def put(kind, a, b, new):
        text = code[:a] + new + code[b:]
        if len(text) <= 65:
            found.append((kind, head + text))

    if re.match(r"\s*(IF|EVALUATE|UNTIL|WHEN|AND|OR|PERFORM UNTIL)\b", bare):
        for m in re.finditer(r">=|<=|(?<![<>])=|>|<|\bEQUAL TO\b", bare):
            before = re.search(r"\bNOT\s+$", bare[: m.start()])
            swap = {">=": ">", "<=": "<", ">": ">=", "<": "<="}
            if before:
                put("comparison", before.start(), m.end(), m[0])
            else:
                put("comparison", m.start(), m.end(), swap.get(m[0]) or "NOT " + m[0])
    for a, b, way in (
        ("ADD", "SUBTRACT", ("TO", "FROM")),
        ("SUBTRACT", "ADD", ("FROM", "TO")),
    ):
        m = re.match(rf"(\s*){a}\b(.*)\b{way[0]}\b", bare)
        if m:
            put(
                "arithmetic",
                m.start(),
                m.end(),
                f"{m[1]}{b}{code[m.start(2) : m.end(2)]}{way[1]}",
            )
    if "COMPUTE" in bare or re.match(r"\s*=", bare):
        for m in re.finditer(r" ([+*/-]) ", bare):
            other = {"+": "-", "-": "+", "*": "/", "/": "*"}[m[1]]
            put("arithmetic", m.start(1), m.end(1), other)
    if not re.search(r"\bPIC\b|\bOCCURS\b", bare):
        for m in NUMBER.finditer(bare):
            put("value", m.start(), m.end(), str(int(m[0]) + 1).zfill(len(m[0])))
        for m in re.finditer(r"'([YN])'", code):
            put("value", m.start(), m.end(), "'N'" if m[1] == "Y" else "'Y'")
    whole = r"\s*(MOVE\s+\S+(\s+OF\s+\S+)?\s+TO\s+\S+|PERFORM\s+[\w-]+|(ADD|SUBTRACT)\s+.*\s(TO|FROM)\s+\S+|(RE)?WRITE\s+.+)"
    if re.fullmatch(whole + r"\s*\.?", code) and " UNTIL" not in code:
        lead = len(code) - len(code.lstrip())
        put("line left out", lead, len(code), "CONTINUE" + "." * code.endswith("."))
    return found


def shorter(row):
    """A field of a record layout that is one place too short."""
    m = re.search(r"\bPIC\s+S?[X9]\((\d+)\)", row[:72])
    if not m or int(m[1]) < 2 or "FILLER" in row:
        return []
    new = str(int(m[1]) - 1).zfill(len(m[1]))
    return [("field too short", row[: m.start(1)] + new + row[m.end(1) :])]


def pieces(text):
    """Where each paragraph of a program begins: (line, name)."""
    rows, on, found = text.split("\n"), False, []
    for n, row in enumerate(rows, 1):
        if len(row) > 6 and row[6] in "*/":
            continue
        on = on or "PROCEDURE DIVISION" in row
        m = re.match(r"^.{6} ([\w-]+)\s*\.\s*$", row[:72])
        if on and m and m[1] not in ("EXIT", "GOBACK"):
            found.append((n, m[1]))
    return found


def planned(folder, each, seed):
    """Up to `each` mistakes for every paragraph that runs, and one for every field."""
    pick, todo = random.Random(seed), []
    lines = defaultdict(set)
    for trace in (folder / "traces").iterdir():
        for m in re.finditer(
            r"(\w+)\.cbl +(\d+)$", trace.read_text(errors="replace"), re.MULTILINE
        ):
            lines[m[1]].add(int(m[2]))
    for program in BATCH:
        text = runnable(program, original(APP, program))
        rows, starts = text.split("\n"), pieces(text)
        held = defaultdict(list)
        for n in sorted(lines[program]):
            row = rows[n - 1]
            if row[6:7] in ("*", "/"):
                continue
            home = [s for s in starts if s[0] <= n]
            # A condition can go on in the lines after the one that is traced.
            more = [
                k
                for k in range(n, min(n + 4, len(rows) + 1))
                if k == n or re.match(r"^.{6}\s+(AND|OR|=)(?![\w-])", rows[k - 1])
            ]
            for k in more:
                held[home[-1] if home else (0, "")] += [
                    (k, *m) for m in mistakes(rows[k - 1])
                ]
        for (at, name), found in sorted(held.items()):
            found = sorted(set(found))
            pick.shuffle(found)
            taken = set()
            for n, kind, row in found:
                if n not in taken and len(taken) < each:
                    taken.add(n)
                    todo.append((f"cbl/{program}.cbl", name, at, n, kind, row))
    used = {
        c
        for p in BATCH
        for c in re.findall(r"^.{6}\s+COPY\s+(\w+)", original(APP, p), re.MULTILINE)
    }
    for name in sorted(used):
        text = (folder / "cpy" / f"{name}.cpy").read_text()
        for n, row in enumerate(text.split("\n"), 1):
            if row[6:7] != "*":
                field = re.match(r"^\s*\d+\s+([\w-]+)", row[7:])
                for kind, new in shorter(row):
                    todo.append((f"cpy/{name}.cpy", field[1], n, n, kind, new))
    return todo


def programs_of(path):
    """What has to be compiled again when a file changes."""
    name = Path(path).stem
    if path.startswith("cbl/"):
        return [name]
    return [p for p in BATCH if re.search(rf"\bCOPY\s+{name}\b", original(APP, p))]


def first_job(programs):
    also = {"CBSTM03A"} if "CBSTM03B" in programs else set()
    return next(j for j, p, *_ in JOBS if p in {*programs, *also})


def trial(each, workers, seed):
    work = Path(tempfile.mkdtemp(prefix="cobol-mistakes-"))
    folder = work / "all"
    # Once with a trace, to know which lines run at all.
    build(APP, work / "traced", "-ftraceall")
    (work / "traced/traces").mkdir()
    file = str(work / "traced/traces/{job}")
    a_day(
        work / "traced",
        work / "day",
        COB_SET_TRACE="Y",
        COB_TRACE_FILE=file,
        COB_TRACE_FORMAT="%F %L",
        seconds=60,
    )
    todo = planned(work / "traced", each, seed)
    build(APP, folder)
    right = a_day(folder, work / "right", keep=True)
    print(len(todo), "mistakes to plant,", len(right), "jobs", flush=True)

    def one(job):
        i, (path, name, _, line, kind, row) = job
        own = work / f"m{i}"
        (own / "bin").mkdir(parents=True)
        shutil.copytree(folder / "cpy", own / "cpy")
        said = {"path": path, "name": name, "line": line, "kind": kind}
        try:
            again = programs_of(path)
            if path.startswith("cpy/"):
                target = own / "cpy" / Path(path).name
                rows = target.read_text().split("\n")
                rows[line - 1] = row
                target.write_text("\n".join(rows))
            for program in again:
                rows = runnable(program, original(APP, program)).split("\n")
                if path.startswith("cbl/"):
                    rows[line - 1] = row
                if compiled(program, "\n".join(rows), own / "bin", own / "cpy"):
                    return said | {"why": "does not compile"}
            came = a_day(folder, own / "day", own / "bin", first_job(again))
            return said | {"jobs": [j for j in came if came[j] != right[j]]}
        except Endless:
            return said | {"why": "never ends"}
        finally:
            shutil.rmtree(own, ignore_errors=True)

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, enumerate(todo)))
    shutil.rmtree(work)
    return {
        "jobs": len(right),
        "not_compiled": sum(r.get("why") == "does not compile" for r in rows),
        "endless": sum(r.get("why") == "never ends" for r in rows),
        "rows": [r for r in rows if "jobs" in r],
    }


def counted(rows):
    """Adds how many files rely on the spot of each mistake, from the map of CodeAtlas."""
    g = samples.graph("sample-carddemo")
    net, found = network(g), []
    paths = {
        p.rpartition(".")[0].lower(): p for p in g.sources if p[:4] in ("cbl/", "cpy/")
    }
    nodes = defaultdict(list)
    for n in g.nodes.values():
        if n.kind in ("program", "paragraph", "field"):
            nodes[n.path].append(n)
    for r in rows:
        here = nodes[paths[r["path"].rpartition(".")[0].lower()]]
        # What stands before the first paragraph belongs to the program itself.
        own = [
            n
            for n in here
            if n.name == r["name"] or not r["name"] and n.kind == "program"
        ]
        if not own:
            continue
        n = min(own, key=lambda n: abs(n.start_line - r["line"]))
        affected = impact(g, [n.id], net, False).affected
        files = files_of(g, net, [n.id], affected)
        called = {
            g.nodes[a.id].path
            for a in affected
            if a.confidence
            and (g.nodes[a.id].kind in CALLABLE or g.nodes[a.id].is_entry_point)
        }
        seen = {"noticed": len(r["jobs"]), "files": len(files)}
        found.append(r | seen | {"called": len(called - {n.path, ""})})
    return found


def summary(kept):
    rows = counted(kept["rows"])
    numbers, paths = learn(rows), sorted({r["path"] for r in rows})
    others = {p: learn([r for r in rows if r["path"] != p]) for p in paths}
    scores = [rated(others[r["path"]], r) for r in rows]
    return {
        "measured_on": str(date.today()),
        "jobs": kept["jobs"],
        "programs": len({p for p in paths if p.startswith("cbl/")}),
        "start": round(numbers[0], 4),
        "slope": round(numbers[1], 4),
        "trial": {
            "project": "CardDemo",
            "unseen": False,
            "files": len(paths),
            "mistakes": len(rows),
            "spread": sum(r["noticed"] >= 2 for r in rows),
            "before": round(order(rows, [r["called"] for r in rows]), 2),
            "now": round(order(rows, scores), 2),
            "groups": groups(rows, scores, SIZES),
        },
    }


def main():
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("--run", action="store_true")
    ask.add_argument("--learn", action="store_true")
    ask.add_argument("--each", type=int, default=4)
    ask.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ask.add_argument("--seed", type=int, default=11)
    want = ask.parse_args()
    if want.run:
        KEPT.write_text(
            json.dumps(trial(want.each, want.workers, want.seed), indent=0) + "\n"
        )
    found = summary(json.loads(KEPT.read_text()))
    whole = json.loads((SAVED / "planted.json").read_text()) | {"cobol": found}
    (SAVED / "planted.json").write_text(json.dumps(whole, indent=1) + "\n")
    print(json.dumps(found, indent=1))


if __name__ == "__main__":
    main()
