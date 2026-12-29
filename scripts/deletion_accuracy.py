"""Whether the static analysis is right about code that is taken out of real projects.

    python scripts/deletion_accuracy.py --count 20 --seed 1
    python scripts/deletion_accuracy.py --project networkx --count 20 --save
    python scripts/deletion_accuracy.py --keep seen.json    judges again without running

A function or class that other code uses is picked at random and deleted in a copy of the
project. Then two things are really done there, before and after: every Python file is
imported, and the project's own tests are run. That is the truth which the static
analysis is held to. No model is asked.

The projects are CodeAtlas itself and large libraries that its setup installs. So they
are here anyway and may be run. The code of projects that somebody indexes in CodeAtlas
never is. Only CodeAtlas and networkx come with their tests. For the others the files
are loaded and no test is run.
"""

import argparse
import ast
import importlib.util
import json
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
from threading import Lock

from codeatlas.accuracy import HERE as SAVED
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.indexing.engine import index

ROOT = Path(__file__).resolve().parent.parent
LEFT_OUT = shutil.ignore_patterns(
    "__pycache__",
    "node_modules",
    ".venv",
    ".git",
    "dist",
    ".codeatlas",
    "*.pyc",
    ".env*",
)
# Loads each file in a process of its own, as one that fails leaves others half loaded.
PROBE = """
import importlib, importlib.util, json, os, sys
folder, listed = sys.argv[1], json.load(sys.stdin)
sys.path[:0] = listed["paths"]
sys.stdout = open(os.devnull, "w")
sys.stderr = sys.stdout
# What the project needs from elsewhere is the same each time, so it is loaded once.
for name in listed["outside"]:
    try:
        importlib.import_module(name)
    except BaseException:
        pass
found = {}
for path, module in listed["files"]:
    out, into = os.pipe()
    if not (child := os.fork()):
        try:
            sys.stderr = sys.stdout
            if module:
                importlib.import_module(module)
            else:
                sys.path.insert(0, os.path.dirname(os.path.join(folder, path)))
                spec = importlib.util.spec_from_file_location("probed", os.path.join(folder, path))
                made = importlib.util.module_from_spec(spec)
                sys.modules["probed"] = made
                spec.loader.exec_module(made)
            said = b"ok"
        except BaseException as exc:
            said = f"{type(exc).__name__}: {exc}"[:200].encode()
        os.write(into, said)
        os._exit(0)
    os.close(into)
    with os.fdopen(out, "rb") as reading:
        found[path] = reading.read().decode()
    os.waitpid(child, 0)
json.dump(found, sys.__stdout__)
"""


# Which modules one has loaded: its own ones, or those of other projects.
NEEDS = """
import importlib, json, sys
folder, listed = sys.argv[1], json.load(sys.stdin)
sys.path[:0] = listed["paths"]
sys.stdout, out = sys.stderr, sys.stdout
for name in listed["load"]:
    try:
        importlib.import_module(name)
    except BaseException:
        pass
found = {n: getattr(m, "__file__", None) or "" for n, m in [*sys.modules.items()]}
own = [n for n, at in found.items() if at.startswith(folder)]
json.dump({"own": own, "others": sorted(found.keys() - own - {"__main__"})}, out)
"""
LIBRARIES = {
    "sqlalchemy": "SQLAlchemy",
    "pygments": "Pygments",
    "huggingface_hub": "Hugging Face Hub",
    "pydantic": "Pydantic",
    "openai": "OpenAI SDK",
    "aiohttp": "aiohttp",
    "botocore": "botocore",
    "mcp": "MCP SDK",
}


def left_out(folder, names):
    """What no copy needs. A file that is compiled beside its source would be loaded in
    its place, and nobody would notice an edit of the source."""
    twins = {
        n
        for n in names
        if n.endswith((".so", ".pyd")) and n.split(".")[0] + ".py" in names
    }
    return LEFT_OUT(folder, names) | twins


class Project:
    def __init__(self, name, source, paths, tests, package):
        self.name, self.source, self.paths = name, source, paths
        # What pytest is given, and which files are imported by their dotted name.
        self.tests, self.package = tests, package


def projects():
    found = {
        "CodeAtlas": Project(
            "CodeAtlas", ROOT, ["backend"], ["backend/tests"], "backend/codeatlas/"
        )
    }
    if spec := importlib.util.find_spec("networkx"):
        home = Path(spec.origin).parent
        found["networkx"] = Project("networkx", home, ["."], ["networkx"], "networkx/")
    for package, name in LIBRARIES.items():
        if spec := importlib.util.find_spec(package):
            home = Path(spec.origin).parent
            found[name] = Project(name, home, ["."], [], package + "/")
    return found


def copy_of(project, folder):
    if project.source != ROOT:
        inside = folder / project.package.strip("/")
        shutil.copytree(project.source, inside, ignore=left_out)
    else:
        shutil.copytree(project.source, folder, ignore=LEFT_OUT, symlinks=True)
    return folder


def surroundings(project, folder):
    # Nothing of this shell, such as the key of a provider, is needed there.
    return {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(folder.parent / "home"),
        "PYTHONPATH": os.pathsep.join(str(folder / p) for p in project.paths),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def needed(project, folder):
    """The modules of other projects that this one loads, unless they load it in turn."""

    def loaded(names):
        done = subprocess.run(
            [sys.executable, "-c", NEEDS, str(folder)],
            input=json.dumps(
                {"load": names, "paths": [str(folder / p) for p in project.paths]}
            ),
            cwd=folder,
            env=surroundings(project, folder),
            capture_output=True,
            text=True,
        )
        return json.loads(done.stdout) if not done.returncode else {}

    others = loaded([Path(project.package).name]).get("others", [])
    return [] if loaded(others).get("own", True) else others


def imported(project, folder, files, outside=()):
    """What importing each file ends in, by path."""
    listed = []
    for path in files:
        module = ""
        if path.startswith(project.package) and "/fixtures/" not in path:
            inside = path.removeprefix("backend/").removesuffix(".py")
            module = inside.replace("/", ".").removesuffix(".__init__")
        listed.append((path, module))
    slices = [listed[i::6] for i in range(6)]

    def one(part):
        done = subprocess.run(
            [sys.executable, "-c", PROBE, str(folder)],
            input=json.dumps(
                {
                    "files": part,
                    "paths": [str(folder / p) for p in project.paths],
                    "outside": list(outside),
                }
            ),
            cwd=folder,
            env=surroundings(project, folder),
            capture_output=True,
            text=True,
            timeout=900,
        )
        if done.returncode:
            sys.exit(done.stderr[-2000:])
        return json.loads(done.stdout)

    with ThreadPoolExecutor(6) as pool:
        return {k: v for found in pool.map(one, slices) for k, v in found.items()}


def tested(project, folder):
    """The tests that fail, and the files with tests that cannot begin."""
    if not project.tests:
        return {"failed": [], "all": False, "said": "It comes without its tests."}
    done = subprocess.run(
        [
            *(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"),
            *("--continue-on-collection-errors", "--tb=no", "-rfE", "-W", "ignore"),
            *project.tests,
        ],
        cwd=folder,
        env=surroundings(project, folder),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", done.stdout, re.M)
    # A conftest or the package itself that cannot load stops all of them.
    whole = not re.search(r"\d+ passed", done.stdout)
    return {"failed": sorted(set(failed)), "all": whole, "said": done.stdout[-300:]}


def without(text, name):
    """The text without one definition at its top level."""
    for node in ast.parse(text).body:
        if getattr(node, "name", "") == name:
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            rows = text.splitlines(True)
            return "".join(rows[: first - 1] + rows[node.end_lineno :])
    return ""


def candidates(g):
    """Functions and classes at the top level that other code uses."""
    used = {
        e.dst
        for e in g.edges
        if e.kind not in ("CONTAINS", "CO_CHANGES") and e.src != e.dst
    }
    found = []
    for n in g.nodes.values():
        if n.id not in used or n.kind not in ("function", "class") or n.layer == "test":
            continue
        if not n.path.endswith(".py") or "/samples/" in n.path or "scripts/" in n.path:
            continue
        above = g.nodes.get(n.parent_id or "")
        if above and above.kind == "module" and without(g.sources[n.path], n.name):
            found.append((n.path, n.name))
    return sorted(set(found))


def node_of(place):
    """How pytest calls a test, without the values that it is run with."""
    return place["path"], place["name"]


def fails(place, truth):
    path, name = node_of(place)
    if truth["all"]:
        return True
    return any(
        f == path or f.startswith(path + "::") and re.search(rf"::{name}(?:\[|$)", f)
        for f in truth["failed"]
    )


def happens(project, folder, before, path, text):
    """What really follows from an edit of one file."""
    copy_of(project, folder)
    (folder / path).write_text(text)
    after = imported(project, folder, sorted(before["imports"]), before["outside"])
    ran = tested(project, folder)
    ran["failed"] = [f for f in ran["failed"] if f not in before["tests"]["failed"]]
    shutil.rmtree(folder)
    return {"imports": after, "tests": ran}


def judge(g, before, path, name, seen):
    """One deletion: what the analysis says, against what was seen to happen."""
    text = without(g.sources[path], name)
    a = analyse(g, [Draft(path=path, text=text)])
    was, now, ran = before["imports"], seen["imports"], seen["tests"]
    really = {p for p in now if was[p] == "ok" and now[p] != "ok"}
    # What did not load before, for want of a setting, tells nothing.
    said = {s.path for s in a.unloaded if not s.late and was.get(s.path) == "ok"}
    first = [t.model_dump() for t in a.tests]
    graded = [fails(t["place"], ran) for t in first]
    return {
        "path": path,
        "name": name,
        "risk": a.risk.score,
        "warned": bool(a.breaks or a.unloaded),
        "said": len(said),
        "really": len(really),
        "missed": sorted(really - said),
        "wrong": sorted(said - really),
        "why": sorted({now[p] for p in really - said})[:3],
        "tests_fail": bool(ran["failed"] or ran["all"]),
        "failing": len(ran["failed"]),
        "first_test_fails": bool(graded and graded[0]),
        "one_of_first_three": any(graded[:3]),
        # Those that are said to fail for certain, and those of them that pass.
        "sure": sum(bool(t["fails"]) for t in first),
        "not_so": [
            t["place"]["name"] for t, ok in zip(first, graded) if t["fails"] and not ok
        ],
        "suggested": [(*node_of(t["place"]), ok) for t, ok in zip(first, graded)],
        "certain": a.reach.certain,
        "possible": a.reach.downstream,
    }


def main():
    known = projects()
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--project", choices=known, nargs="*", default=list(known))
    options.add_argument("--count", type=int, default=20)
    options.add_argument("--seed", type=int, default=1)
    options.add_argument("--aside", type=int, default=4, help="copies at a time")
    options.add_argument("--save", action="store_true", help="keep the scores")
    options.add_argument("--out", default="", help="write every row to this file")
    options.add_argument(
        "--keep", default="", help="remember here what really happened"
    )
    chosen = options.parse_args()
    summary, rows = [], {}
    keep = Path(chosen.keep) if chosen.keep else None
    known_before = json.loads(keep.read_text()) if keep and keep.is_file() else {}
    with tempfile.TemporaryDirectory() as directory:
        for name in chosen.project:
            project, home = known[name], Path(directory).resolve() / name
            home.mkdir()
            whole = copy_of(project, home / "original")
            g = index(whole, persist=False)
            files = [
                p
                for p in g.sources
                if p.endswith(".py") and "/fixtures/" not in p and "/samples/" not in p
            ]
            seen = known_before.setdefault(name, {})
            if not (before := seen.get("")):
                outside = needed(project, whole)
                before = {
                    "outside": outside,
                    "imports": imported(project, whole, files, outside),
                    "tests": tested(project, whole),
                }
            seen[""] = before
            print(f"\n{name}: {len(g.sources)} files.", before["tests"]["said"][-120:])
            picks = candidates(g)
            random.Random(chosen.seed).shuffle(picks)
            picks = picks[: chosen.count]

            writing = Lock()

            def one(numbered):
                n, (path, what) = numbered
                key = f"{path} {what}"
                if key not in seen:
                    text = without(g.sources[path], what)
                    found = happens(project, home / f"copy{n}", before, path, text)
                    with writing:
                        seen[key] = found
                        if keep:
                            keep.write_text(json.dumps(known_before))
                return judge(g, before, path, what, seen[key])

            with ThreadPoolExecutor(chosen.aside) as pool:
                rows[name] = []
                for row in pool.map(one, enumerate(picks)):
                    rows[name].append(row)
                    tell(row)
            summary.append(
                summed(
                    name, len(g.sources), rows[name], chosen.seed, bool(project.tests)
                )
            )
            print("\n", json.dumps(summary[-1], indent=1))
    if chosen.out:
        Path(chosen.out).write_text(json.dumps(rows, indent=1))
    if chosen.save:
        today, at = date.today().isoformat(), SAVED / "deletions.json"
        # What was not measured now keeps the figures that it had.
        old = json.loads(at.read_text())["projects"] if at.is_file() else []
        latest = {p["project"]: p for p in [*old, *summary]}
        kept = {
            "measured_on": today,
            "projects": [latest[name] for name in known if name in latest],
        }
        at.write_text(json.dumps(kept, indent=1) + "\n")


def tell(r):
    print(
        f"{r['name']:32} cannot load: said {r['said']:3}, really {r['really']:3}",
        f"| tests: {r['failing']:4} fail, first suggested",
        "fails" if r["first_test_fails"] else "passes" if r["suggested"] else "none",
        "" if not r["missed"] else f"| MISSED {r['missed'][:3]} {r['why'][:1]}",
        "" if not r["wrong"] else f"| WRONG {r['wrong'][:3]}",
        "" if not r["not_so"] else f"| PASSES {r['not_so'][:3]}",
        "" if r["warned"] or not (r["really"] or r["tests_fail"]) else "| NO WARNING",
        flush=True,
    )


def summed(name, files, rows, seed, tested):
    # Without its tests, nobody can say which of them would fail.
    noticed = [r for r in rows if r["tests_fail"] and tested]
    return {
        "project": name,
        "files": files,
        "seed": seed,
        "deletions": len(rows),
        "warned": sum(r["warned"] for r in rows),
        # Each file that did not load, over all deletions.
        "not_loading": sum(r["really"] for r in rows),
        "found": sum(r["really"] - len(r["missed"]) for r in rows),
        "false_alarms": sum(len(r["wrong"]) for r in rows),
        "exact": sum(not r["missed"] and not r["wrong"] for r in rows),
        "tested": tested,
        # Deletions that the project's own tests notice.
        "noticed": len(noticed),
        # Tests that were said to fail for certain, and how many really did.
        "sure": sum(r["sure"] for r in rows if tested),
        "sure_right": sum(r["sure"] - len(r["not_so"]) for r in rows if tested),
        "first_test": sum(r["first_test_fails"] for r in noticed),
        "first_three": sum(r["one_of_first_three"] for r in noticed),
    }


if __name__ == "__main__":
    main()
