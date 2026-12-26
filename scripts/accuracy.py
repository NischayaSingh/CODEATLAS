"""Score the call links against published call graphs that this project did not write.

    python scripts/accuracy.py python <sources> --benchmark <PyCG checkout>
    python scripts/accuracy.py ts <folder of projects>
    python scripts/accuracy.py sol <folder of projects>

PyCG's macro-benchmark is 60 real Python packages with a checked call graph each.
`scripts/accuracy_sources.py` fetches the packages at the pinned commits. Nothing in
them is run: the files are only read.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

LINKS = {"CALLS", "INSTANTIATES"}
LAMBDA = re.compile(r"\.<lambda\d*>")


def held_out(name):
    """Half of the packages, chosen by the hash of their names before any scoring."""
    return hashlib.sha256(name.encode()).digest()[0] % 2 == 0


def constructors(g):
    """The `__init__` that runs when each class is created, when it is in the project."""
    own = {
        n.parent_id: n.qualname
        for n in g.nodes.values()
        if n.name == "__init__" and n.kind == "method"
    }
    parents = {}
    for e in g.edges:
        if e.kind == "INHERITS":
            parents.setdefault(e.src, []).append(e.dst)

    def find(key, seen=()):
        if key in own:
            return own[key]
        for parent in parents.get(key, ()):
            if parent not in seen and (found := find(parent, (*seen, key))):
                return found
        return None

    return find


def links(root):
    """Every call link between two pieces of project code, by qualified name."""
    from codeatlas.indexing.engine import index

    g = index(root, persist=False)
    init = constructors(g)
    found = {}
    for e in g.edges:
        if e.kind not in LINKS or e.resolution == "unresolved":
            continue
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if not a.path or not b.path:
            continue
        callee = init(b.id) if b.kind == "class" else b.qualname
        while a.kind == "class":
            # A class body runs as part of whatever holds the class.
            a = g.nodes[a.parent_id]
        if callee:
            pair = (a.qualname, callee)
            found[pair] = max(found.get(pair, 0), e.confidence)
    return found


def fold(name):
    """A lambda is drawn as part of the function that holds it, not on its own."""
    return LAMBDA.sub("", name)


def package(job):
    name, spec, truth_file, source = job
    base = (source / spec["root"]).resolve()
    skip = {(source / p).resolve() for p in spec.get("exclude", [])}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / name
        work.mkdir()
        for item in spec["packages"]:
            src, dst = base / item, work / item
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(
                    src,
                    dst,
                    ignore=lambda at, names: [
                        n for n in names if (Path(at) / n).resolve() in skip
                    ],
                )
            else:
                shutil.copyfile(src, dst)
        if not any(work.rglob("*.py")):
            raise FileNotFoundError(f"the source of {name} is missing: {source}")
        os.environ["CODEATLAS_DATA"] = tmp + "/data"
        found = links(work)
    raw = json.loads(truth_file.read_text())
    tops = {Path(p).parts[0].removesuffix(".py") for p in spec["packages"]}
    inside = {
        (fold(a), fold(b))
        for a, callees in raw.items()
        for b in callees
        if b.split(".")[0] in tops
    }
    # Calling a lambda is part of its own function once the two are one item.
    inside = {(a, b) for a, b in inside if a != b}
    return name, {k: v for k, v in found.items() if k[0] != k[1]}, inside


def compiled(job):
    """One project, marked by its own language's compiler, call by call."""
    from codeatlas.indexing.engine import index

    name, language, folder = job
    here = Path(__file__).resolve().parent
    said = subprocess.run(
        [
            "node",
            "--max-old-space-size=8000",
            "--stack-size=8000",
            here / "compiler_links.cjs",
        ]
        + [language, folder],
        capture_output=True,
        check=True,
        text=True,
    )
    truth = json.loads(said.stdout)
    for problem in truth.get("problems", []):
        print(name, problem, file=sys.stderr)
    # Every way the compiler and this project may write down the same place.
    known = {}
    for i, (path, lines, to, starts, called) in enumerate(truth["calls"]):
        for line in lines:
            for start in starts:
                known.setdefault((path, line, to, start), set()).add(i)
    unsure = {(path, line) for path, lines, *_ in [
        (p, ls) for p, ls in truth["undecided"]] for line in lines}  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["CODEATLAS_DATA"] = tmp
        g = index(folder, persist=False)
    found, wrong, read = set(), [], set(truth["read"])
    skipped = set()
    for e in g.edges:
        if e.kind not in LINKS or e.resolution in ("unresolved", "heuristic"):
            continue
        b = g.nodes[e.dst]
        if not b.path or b.kind not in ("function", "method", "class"):
            continue
        if b.name == "constructor" and b.lang == "ts":
            b = g.nodes[b.parent_id]
        for ev in e.evidence:
            if ev.path not in read:
                continue
            hit = known.get((ev.path, ev.line, b.path, b.start_line))
            if hit:
                found |= hit
            elif (ev.path, ev.line) in unsure:
                skipped.add((ev.path, ev.line, b.path, b.start_line))
            else:
                wrong.append((ev.path, ev.line, b.path, b.start_line, b.name))
    # The same function called twice on a line is one call here.
    calls = {}
    for i, (path, lines, to, starts, called) in enumerate(truth["calls"]):
        calls.setdefault((path, lines[-1], to, starts[0]), set()).add(i)
    missed = [k for k, v in calls.items() if not v & found]
    names = {(c[2], c[3][0]): c[4] for c in truth["calls"]}
    return name, {
        "right": len(calls) - len(missed),
        "wrong": len(set(wrong)),
        "missed": len(missed),
        "unchecked": len(skipped),
    }, sorted(set(wrong)), [(*k, names[k[2:]]) for k in sorted(missed)]  # fmt: skip


def by_compiler(args):
    jobs = [
        (p.name, args.language, p.resolve())
        for p in sorted(args.sources.iterdir())
        if p.is_dir() and (not args.only or p.name in args.only)
    ]
    total, rows = Counter(), {}
    with ProcessPoolExecutor(3) as pool:
        for name, row, wrong, missed in pool.map(compiled, jobs):
            total.update(row)
            p, r = rates(row["right"], row["wrong"], row["missed"])
            rows[name] = row
            print(f"{name:26} {p:6.1%} {r:6.1%} {row}")
            if args.show:
                for tag, places in (("wrong", wrong), ("missed", missed)):
                    for path, line, to, start, called in places:
                        print(tag, name, f"{path}:{line} -> {to}:{start} {called}")
    p, r = rates(total["right"], total["wrong"], total["missed"])
    whole = {"projects": len(rows), "precision": p, "recall": r, **total}
    return {"summary": {"whole": whole}, "projects": rows}


def written(g, node, language):
    """A node's name the way the published answers for that language write it."""
    chain = []
    while node and node.kind in ("function", "method", "class"):
        chain.insert(0, node)
        node = g.nodes.get(node.parent_id)
    path = Path(chain[0].path if chain else node.path)
    if language == "java":
        kinds = [n.name for n in chain if n.kind == "class"]
        called = chain[-1].name if chain and chain[-1].kind == "method" else "<init>"
        if kinds and called == kinds[-1]:
            called = "<init>"
        holder = "$".join(kinds)
        return f"{'.'.join((*path.parent.parts, holder))}:{called}"
    parts = [*path.with_suffix("").parts, *(n.name for n in chain)]
    return ".".join(parts).replace(".index.", ".").removesuffix(".index")


def answers(case, language):
    """The published links of one small program, between pieces of its own code."""
    raw = json.loads((case / "callgraph.json").read_text())
    if language == "java":
        return {
            (a.partition("(")[0], b.partition("(")[0])
            for a, to in raw.items()
            for b in to
            if b.split(".")[0] not in ("java", "javax")
        }
    return {(a, b) for a, to in raw.items() for b in to if not b.startswith("<")}


def small_programs(args):
    """Tiny programs, one per language feature, each with its published answer."""
    from codeatlas.indexing.engine import index

    language = args.language
    total, groups = Counter(), {}
    for truth_file in sorted(args.sources.rglob("callgraph.json")):
        case = truth_file.parent
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / case.name
            shutil.copytree(case, work, ignore=lambda at, names: ["callgraph.json"])
            os.environ["CODEATLAS_DATA"] = tmp + "/data"
            g = index(work, persist=False)
        found = set()
        for e in g.edges:
            a, b = g.nodes[e.src], g.nodes[e.dst]
            if e.kind not in LINKS or e.resolution == "unresolved":
                continue
            if a.path and b.path and b.kind in ("function", "method", "class"):
                found.add((written(g, a, language), written(g, b, language)))
        truth = answers(case, language)
        if language == "java":
            # Only the calls a program was written to show are in its answer.
            found = {(a, b) for a, b in found if a in {c for c, _ in truth}}
        else:
            # Creating an object is listed only where a constructor is written.
            found = {
                (a, f"{b}.constructor" if (a, f"{b}.constructor") in truth else b)
                for a, b in found
            }
            made = {written(g, n, language) for n in g.nodes.values() if n.kind == "class"}  # fmt: skip
            found = {(a, b) for a, b in found if b not in made or (a, b) in truth}
        row = Counter(
            right=len(found & truth),
            wrong=len(found - truth),
            missed=len(truth - found),
        )
        total.update(row)
        groups.setdefault(case.parent.name, Counter()).update(row)
        if args.show:
            for tag, pairs in (("wrong", found - truth), ("missed", truth - found)):
                for a, b in sorted(pairs):
                    print(tag, f"{case.parent.name}/{case.name}", a, "->", b)
    for name, row in groups.items():
        p, r = rates(row["right"], row["wrong"], row["missed"])
        print(f"{name:26} {p:6.1%} {r:6.1%} {dict(row)}")
    p, r = rates(total["right"], total["wrong"], total["missed"])
    whole = {"programs": len(list(args.sources.rglob("callgraph.json"))), **total}
    whole["recall"] = r
    if language != "java":
        whole["precision"] = p
    return {"summary": {"small_programs": whole}, "projects": groups}


def rates(right, wrong, missed):
    p = right / (right + wrong) if right + wrong else 1.0
    r = right / (right + missed) if right + missed else 1.0
    return p, r


def python(args):
    here = args.benchmark / "evaluation" / "macro-benchmark"
    specs = tomllib.loads((here / "projects.toml").read_text())
    jobs = [
        (n, s, here / "ground-truth" / f"{n}.json", args.sources / n)
        for n, s in specs.items()
        if not args.only or n in args.only
        if args.part == "all" or held_out(n) == (args.part == "held-out")
    ]
    totals = {True: Counter(), False: Counter()}
    rows = {}
    with ProcessPoolExecutor(6) as pool:
        for name, found, truth in pool.map(package, jobs):
            drawn = set(found)
            row = {
                "right": len(drawn & truth),
                "wrong": len(drawn - truth),
                "missed": len(truth - drawn),
            }
            totals[held_out(name)].update(row)
            rows[name] = {"held_out": held_out(name), **row}
            if args.show:
                for tag, edges in (("wrong", drawn - truth), ("missed", truth - drawn)):
                    for a, b in sorted(edges):
                        print(tag, name, a, "->", b, found.get((a, b), ""))
    if not args.show:
        for name, row in rows.items():
            p, r = rates(row["right"], row["wrong"], row["missed"])
            print(f"{name:20} {p:6.1%} {r:6.1%} {row}")
    summary = {}
    for held, t in totals.items():
        if not t:
            continue
        p, r = rates(t["right"], t["wrong"], t["missed"])
        key = "held_out" if held else "development"
        count = sum(v["held_out"] == held for v in rows.values())
        summary[key] = {"projects": count, "precision": p, "recall": r, **t}
    return {"summary": summary, "projects": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=["python", "ts", "sol", "js", "java"])
    parser.add_argument("sources", type=Path, help="a folder of projects")
    parser.add_argument("--benchmark", type=Path, help="a checkout of PyCG")
    parser.add_argument("--only", nargs="*")
    parser.add_argument(
        "--part", choices=["all", "development", "held-out"], default="all"
    )
    parser.add_argument("--show", action="store_true", help="list every mistake")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    marks = {"python": python, "js": small_programs, "java": small_programs}
    result = marks.get(args.language, by_compiler)(args)
    print(json.dumps(result["summary"], indent=2), file=sys.stderr)
    if args.save:
        args.save.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
