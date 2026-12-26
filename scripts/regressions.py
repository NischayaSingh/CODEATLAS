"""Do the tests that CodeAtlas suggests catch real regressions?

For each merged pull request, the change is undone in the source while its tests are
kept. That brings back the exact fault the pull request removed. The whole test suite
says which tests notice, and three ways of choosing tests are held against it:

  CodeAtlas   the tests its change report lists, in its order
  folder      every test in the folder that matches the changed code's folder
  file name   the test files named after a changed file, such as test_cart.py

    python scripts/regressions.py find     # choose the pull requests, needs gh
    python scripts/regressions.py run      # run the test suites, needs uv and git
    python scripts/regressions.py report   # the table, from the saved results
    python scripts/regressions.py walk     # one pull request, step by step

Every commit is recorded in docs/regressions.json. The test suites are other
people's code: on a Mac they run without network and without your home folder.
"""

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from math import comb
from pathlib import Path, PurePosixPath
from statistics import median

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "docs" / "regressions.json"
SHOWN = HERE.parent / "backend" / "codeatlas" / "accuracy" / "regressions.json"
WORK = Path(os.getenv("REGRESSIONS_WORK", HERE.parent / ".codeatlas" / "regressions"))
# "tune" projects were used while the ranking was written. Only "test" is reported.
PROJECTS = json.loads((HERE / "regressions_projects.json").read_text())

RECORDER = """
import json, os
seen = {}
def pytest_runtest_logreport(report):
    old = seen.get(report.nodeid)
    if report.failed: seen[report.nodeid] = "failed"
    elif report.when == "call" and old is None: seen[report.nodeid] = report.outcome
def pytest_collectreport(report):
    if report.failed: seen["collect:" + report.nodeid] = "failed"
def pytest_sessionfinish(session):
    if not hasattr(session.config, "workerinput"):
        with open(os.environ["RECORD_TO"], "w") as f: json.dump(seen, f)
"""


def sh(*args, cwd=None, check=True, **kw):
    run = subprocess.run(
        [str(a) for a in args],
        check=False,
        cwd=cwd,
        capture_output=True,
        text=True,
        **kw,
    )
    if check and run.returncode:
        raise RuntimeError(f"{args}: {run.stderr[-1500:] or run.stdout[-1500:]}")
    return run.stdout


def is_test_path(path):
    p = PurePosixPath(path)
    return (
        bool({"tests", "test", "testing"} & set(p.parts[:-1]))
        or p.name.startswith("test_")
        or p.name in ("conftest.py", "tests.py")
    )


def find(args):
    """The newest merged pull requests that change both source and tests."""
    saved = json.loads(OUT.read_text()) if OUT.exists() else {"pulls": []}
    known = {(p["repo"], p["number"]) for p in saved["pulls"]}
    for repo, spec in PROJECTS.items():
        if args.only and repo not in args.only:
            continue
        page, found = 1, 0
        while found < args.candidates and page < 12:
            rows = json.loads(
                sh("gh", "api", f"repos/{repo}/pulls?state=closed&per_page=100"
                   f"&sort=created&direction=desc&page={page}")
            )  # fmt: skip
            page += 1
            for pr in rows:
                if not pr["merged_at"] or pr["user"]["type"] == "Bot":
                    continue
                if found >= args.candidates:
                    break
                files = json.loads(
                    sh("gh", "api", f"repos/{repo}/pulls/{pr['number']}/files"
                       "?per_page=100")
                )  # fmt: skip
                names = [f["filename"] for f in files if f["filename"][-3:] == ".py"]
                source = [
                    n
                    for n in names
                    if n.startswith(spec["source"]) and not is_test_path(n)
                ]
                if not source or not any(map(is_test_path, names)) or len(files) > 60:
                    continue
                found += 1
                if (repo, pr["number"]) in known:
                    continue
                saved["pulls"].append(
                    {
                        "repo": repo,
                        "number": pr["number"],
                        "title": pr["title"],
                        "merged": pr["merged_at"][:10],
                        "commit": pr["merge_commit_sha"],
                        "role": spec["role"],
                    }
                )
        print(repo, found)
    OUT.write_text(json.dumps(saved, indent=1) + "\n")


def guarded(command, box):
    """Other people's tests: no network, no home folder, writes only in `box`."""
    if sys.platform != "darwin":
        return command
    home = Path.home()
    allowed = [box, HERE.parent / ".venv", home / ".local/share/uv"]
    rules = "".join(f'(allow file-read-data (subpath "{p}"))' for p in allowed)
    profile = (
        "(version 1)(allow default)(deny network*)"
        '(allow network* (local ip "localhost:*"))'
        '(allow network* (remote ip "localhost:*"))(allow network* (remote unix))'
        f'(deny file-read-data (subpath "{home}")){rules}'
        f'(deny file-write* (subpath "{home}"))'
        f'(allow file-write* (subpath "{box}"))'
    )
    return ["sandbox-exec", "-p", profile, *command]


def suite(tree, box, spec, name):
    """The outcome of every test, by its id without parameters."""
    record = box / f"{name}.json"
    record.unlink(missing_ok=True)
    (box / "plugin").mkdir(exist_ok=True)
    (box / "plugin" / "atlas_recorder.py").write_text(RECORDER)
    (box / "home").mkdir(exist_ok=True)
    env = {
        "PATH": f"{box / 'env/bin'}:/usr/bin:/bin",
        "HOME": str(box / "home"),
        "TMPDIR": str(box / "home"),
        "LANG": "en_US.UTF-8",
        "PYTHONPATH": f"{box / 'plugin'}",
        "PYTHONDONTWRITEBYTECODE": "1",
        "RECORD_TO": str(record),
        **spec.get("env", {}),
    }
    command = [box / "env/bin/python", "-m", "pytest", "-q", "-p", "atlas_recorder"]
    command += [
        "-p",
        "no:cacheprovider",
        "--tb=no",
        "--continue-on-collection-errors",
        *spec.get("pytest", ["tests"]),
    ]
    command = guarded(list(map(str, command)), box)
    try:
        run = subprocess.run(
            command,
            check=False,
            cwd=tree,
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
        )
    except subprocess.TimeoutExpired:
        return None, "timed out"
    if not record.exists():
        return None, (run.stdout + run.stderr)[-600:]
    outcome = {}
    rank = {"passed": 0, "skipped": 1, "failed": 2}
    for key, said in json.loads(record.read_text()).items():
        base = key.split("[")[0]
        if base not in outcome or rank[said] > rank[outcome[base]]:
            outcome[base] = said
    return outcome, ""


def noticed(before, after):
    """Tests that passed with the fix and do not pass without it."""
    broken = {k[8:] for k, v in after.items() if k.startswith("collect:")}
    return sorted(
        t
        for t, said in before.items()
        if said == "passed"
        and (after.get(t) == "failed" or t not in after and any(
            t.split("::")[0] == b or t.startswith(b.rstrip("/") + "/") or not b
            for b in broken
        ))
    )  # fmt: skip


def codeatlas(tree, box, patch):
    """The tests of the change report, best first, as pytest names them."""
    from codeatlas.analysis.intel import contents, network, read_diff
    from codeatlas.analysis.report import build
    from codeatlas.analysis.selection import choose
    from codeatlas.indexing.engine import index

    os.environ["CODEATLAS_DATA"] = str(box / "data")
    started = time.perf_counter()
    g = index(tree, persist=False)
    net = network(g)
    reading = read_diff(g, patch)
    report = build(g, reading.ids, net, reading, recent=False)
    names = []
    changed = contents(g, report.impact.changed, net)
    order, _ = choose(g, net, changed, report.impact.tests, reading.wording)
    for i in order:
        n = g.nodes[i]
        top = n
        while top.kind != "module" and top.parent_id in g.nodes:
            top = g.nodes[top.parent_id]
        inside = n.qualname[len(top.qualname) + 1 :]
        names.append(f"{n.path}::{inside.replace('.', '::')}")
    return names, round(time.perf_counter() - started, 2)


def by_folder(tests, changed, spec):
    """Tests beside the changed code, or in the matching folder of the test tree."""
    chosen = set()
    for path in changed:
        folder = PurePosixPath(path).parent
        inside = [p for p in folder.parts if p not in ("src",)][1:]
        places = [str(folder)]
        for root in spec.get("test_roots", ["tests"]):
            for depth in range(len(inside), -1, -1):
                places.append("/".join([root, *inside[:depth]]))
        for place in places:
            found = {t for t in tests if t.startswith(place.rstrip("/") + "/")}
            if found:
                chosen |= found
                break
    return sorted(chosen)


def by_name(tests, changed):
    stems = {PurePosixPath(p).stem.strip("_") for p in changed}
    stems |= {PurePosixPath(p).parent.name for p in changed if "__init__" in p}
    wanted = {f"test_{s}" for s in stems} | {f"{s}_test" for s in stems}
    wanted |= {f"test_{s}s" for s in stems} | {f"{s}_tests" for s in stems}
    return sorted(t for t in tests if PurePosixPath(t.split("::")[0]).stem in wanted)


def prepare(repo, spec):
    box = WORK / repo.replace("/", "__")
    tree = box / "tree" / repo.split("/")[1]
    if not tree.exists():
        tree.parent.mkdir(parents=True, exist_ok=True)
        sh("git", "clone", "-q", f"https://github.com/{repo}", tree)
    return box, tree


def checkout(tree, commit):
    sh("git", "checkout", "-q", "-f", "--detach", commit, cwd=tree)
    # Ignored files stay: some packages write their version there when installed.
    sh("git", "clean", "-qfd", cwd=tree)


def install(box, tree, spec):
    if not (box / "env").exists():
        sh("uv", "venv", "-q", "--python", spec.get("python", "3.12"), box / "env")
    sh("uv", "pip", "install", "-q", "--python", box / "env/bin/python",
       "-e", str(tree) + spec.get("extras", ""), "pytest", *spec.get("needs", []),
       cwd=tree)  # fmt: skip


def outcomes(tree, box, spec, source, parent):
    """The tests that pass every time with the change, and those that need it."""
    before, why = suite(tree, box, spec, "before")
    again, why = suite(tree, box, spec, "again") if before else (None, why)
    if not before or not again:
        return [], [], "the suite does not run: " + why.strip()[-300:]
    steady = {t for t in before if before[t] == again.get(t) == "passed"}
    if len(steady) < 0.5 * len(before):
        return [], [], f"only {len(steady)} of {len(before)} tests pass here"
    for status, path in source:
        if status == "A":
            (tree / path).unlink()
        else:
            sh("git", "checkout", parent, "--", path, cwd=tree)
    after, why = suite(tree, box, spec, "after")
    if after is None:
        return [], [], "nothing runs without the change: " + why.strip()[-200:]
    failing = [t for t in noticed(before, after) if t in steady]
    if not failing:
        return [], [], "no test notices"
    if len(failing) > 0.5 * len(steady):
        why = f"{len(failing)} of {len(steady)} tests fail, so any choice would do"
        return [], [], why
    return sorted(steady), failing, ""


def one(pr, spec):
    box, tree = prepare(pr["repo"], spec)
    checkout(tree, pr["commit"])
    parent = sh("git", "rev-parse", "HEAD^1", cwd=tree).strip()
    pr["base"] = parent
    listed = sh(
        "git", "diff", "--name-status", "--no-renames", parent, "HEAD", cwd=tree
    )
    rows = [r.split("\t") for r in listed.splitlines()]
    source = [
        (s, p)
        for s, p in rows
        if p.endswith(".py") and p.startswith(spec["source"]) and not is_test_path(p)
    ]
    if pr["title"].startswith(("Merge ", "Stable")):
        return "merges one branch into another"
    if not source:
        return "changes no source"
    paths = [p for _, p in source]
    patch = sh("git", "diff", "--no-renames", "HEAD", parent, "--", *paths, cwd=tree)
    # The suites take minutes and the suggestions seconds, so outcomes are kept.
    kept = box / "outcomes" / f"{pr['number']}.json"
    if kept.exists():
        steady, failing, why = json.loads(kept.read_text())
    else:
        if spec["installed"] != pr["repo"]:
            install(box, tree, spec)
            spec["installed"] = pr["repo"]
        steady, failing, why = outcomes(tree, box, spec, source, parent)
        kept.parent.mkdir(exist_ok=True)
        kept.write_text(json.dumps([steady, failing, why]))
        checkout(tree, pr["commit"])
    if why:
        return why
    suggested, seconds = codeatlas(tree, box, patch)
    tests = sorted(steady)
    known = set(tests)
    picks = {
        "codeatlas": [t for t in dict.fromkeys(suggested) if t in known],
        "folder": by_folder(tests, paths, spec),
        "file name": by_name(tests, paths),
    }
    pr["changed"] = paths
    pr["tests"] = len(tests)
    pr["failing"] = failing
    pr["seconds"] = seconds
    pr["top_five"] = picks["codeatlas"][:5]
    pr["choices"] = {
        how: {
            "selected": len(chosen),
            "caught": len(set(chosen) & set(failing)),
            "top_five": top_five(how, chosen, failing),
            "first_hit": next(
                (i + 1 for i, t in enumerate(chosen) if t in set(failing)), None
            )
            if how == "codeatlas"
            else None,
        }
        for how, chosen in picks.items()
    }
    pr["missed"] = sorted(set(failing) - set(picks["codeatlas"]))[:20]
    return ""


def top_five(how, chosen, failing):
    """Whether five tests include a failing one. Without an order, the chance of it."""
    hits = len(set(chosen) & set(failing))
    if how == "codeatlas":
        return float(bool(set(chosen[:5]) & set(failing)))
    if len(chosen) <= 5:
        return float(hits > 0)
    return round(1 - comb(len(chosen) - hits, 5) / comb(len(chosen), 5), 4)


def store(pr):
    """Saves one result. Projects can be run side by side, so the file is locked."""
    with open(WORK / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fresh = json.loads(OUT.read_text())
        place = next(
            i
            for i, p in enumerate(fresh["pulls"])
            if (p["repo"], p["number"]) == (pr["repo"], pr["number"])
        )
        fresh["pulls"][place] = pr
        OUT.write_text(json.dumps(fresh, indent=1) + "\n")


def run(args):
    saved = json.loads(OUT.read_text())
    for repo, spec in PROJECTS.items():
        if args.only and repo not in args.only:
            continue
        spec["installed"] = ""
        if args.again:
            for pr in saved["pulls"]:
                if pr["repo"] == repo and pr.keys() & {"skipped", "choices"}:
                    pr.pop("skipped", None)
                    pr.pop("choices", None)
                    store(pr)
        done = sum(
            p["repo"] == repo and "choices" in p and not args.again
            for p in saved["pulls"]
        )
        for pr in saved["pulls"]:
            if pr["repo"] != repo or done >= spec.get("wanted", 10):
                continue
            if ("choices" in pr or "skipped" in pr) and not args.again:
                continue
            for old in ("skipped", "choices"):
                pr.pop(old, None)
            try:
                why = one(pr, spec)
            except (RuntimeError, subprocess.SubprocessError, OSError) as exc:
                why = f"{type(exc).__name__}: {str(exc)[-400:]}"
            if why:
                pr["skipped"] = why
            done += not why
            print(repo, pr["number"], why or pr["choices"], flush=True)
            store(pr)


def report(args):
    """The table, and for the Trust view the same numbers as a file."""
    pulls = [p for p in json.loads(OUT.read_text())["pulls"] if "choices" in p]
    for role in ("tune", "test"):
        rows = [p for p in pulls if p["role"] == role]
        if not rows:
            continue
        print(
            f"\n{role}: {len(rows)} pull requests, {len({p['repo'] for p in rows})} projects"
        )
        print(
            f"{'':10} top five  tests chosen  share of suite  nothing caught  some missed  failures caught"
        )
        ways = []
        for how in ("codeatlas", "folder", "file name"):
            c = [p["choices"][how] for p in rows]
            share = [x["selected"] / p["tests"] for x, p in zip(c, rows, strict=True)]
            none = sum(not x["caught"] for x in c)
            some = sum(
                x["caught"] < len(p["failing"]) for x, p in zip(c, rows, strict=True)
            )
            caught = sum(x["caught"] for x in c) / sum(len(p["failing"]) for p in rows)
            print(
                f"{how:10} {sum(x['top_five'] for x in c) / len(c):8.0%}"
                f"  {median(x['selected'] for x in c):12.0f}  {median(share):14.0%}"
                f"  {none:9} of {len(c)}  {some:6} of {len(c)}  {caught:15.0%}"
            )  # fmt: skip
            ways.append(
                {
                    "name": how,
                    "top_five": sum(x["top_five"] for x in c) / len(c),
                    "tests": median(x["selected"] for x in c),
                    "share": median(share),
                    "caught": caught,
                    "nothing_caught": none,
                }
            )
        if role == "test":
            repos = sorted({p["repo"] for p in rows})
            said = {"pulls": len(rows), "projects": repos, "ways": ways}
            SHOWN.write_text(json.dumps(said, indent=1) + "\n")


def walk(args):
    """Delete one function of a real pull request and follow what happens.

    As it comes, this is the check that a payment notice was really sent by Stripe,
    in django-payments as pull request 510 left it.
    """
    from codeatlas.analysis.intel import network, read_diff
    from codeatlas.analysis.report import build
    from codeatlas.indexing.engine import index

    spec = dict(PROJECTS[args.repo])
    box, tree = prepare(args.repo, spec)
    checkout(tree, args.commit)
    install(box, tree, spec)
    os.environ["CODEATLAS_DATA"] = str(box / "data")
    g = index(tree, persist=False)
    gone = [n for n in g.nodes.values() if n.qualname.endswith("." + args.function)]
    if len(gone) != 1:
        raise SystemExit(f"{len(gone)} functions are called {args.function}")
    gone = gone[0]
    file = tree / gone.path
    lines = file.read_text().splitlines(keepends=True)
    kept = lines[: gone.start_line - 1] + lines[gone.end_line :]

    def heading(text):
        print(f"\n## {text}\n")

    print(f"# {args.repo} at {args.commit[:10]}")
    print(sh("git", "log", "-1", "--format=%s (%ad)", "--date=short", cwd=tree).strip())
    heading("Deleted")
    print(f"{gone.path}:{gone.start_line}-{gone.end_line} {args.function}")
    print("".join(lines[gone.start_line - 1 : gone.end_line]))
    file.write_text("".join(kept))
    patch = sh("git", "diff", "--no-renames", cwd=tree)
    (box / "walk.patch").write_text(patch)
    sh("git", "checkout", "-q", "--", ".", cwd=tree)

    net = network(g)
    reading = read_diff(g, patch)
    report = build(g, reading.ids, net, reading, recent=False)
    heading("Who depends on it")
    for trail in report.trails:
        for s in trail.steps:
            said = f"   {s.verb}" if s.verb else "  "
            source = (tree / s.path).read_text().splitlines() if s.path else [""]
            print(f"{said} {s.name}  [{s.path}:{s.line}]  {source[s.line - 1].strip()}")
        print()
    heading("Where the analysis stops")
    for s in report.stops:
        text = (tree / s.path).read_text().splitlines()[s.line - 1].strip()
        why = "a library" if s.known else "nothing says what this is"
        print(f"{s.by} -> {s.name}  [{s.path}:{s.line}]  {text}  ({why})")

    heading("Tests to run first, in order")
    names = []
    for s in report.tests:
        n = top = g.nodes[s.id]
        while top.kind != "module" and top.parent_id in g.nodes:
            top = g.nodes[top.parent_id]
        inside = n.qualname[len(top.qualname) + 1 :]
        names.append(f"{n.path}::{inside.replace('.', '::')}")
    for i, name in enumerate(names):
        print(f"{i + 1}. {name}")

    heading("What happens when they are run")
    whole, why = suite(tree, box, spec, "before")
    if not whole:
        raise SystemExit(why)
    file.write_text("".join(kept))
    chosen = {**spec, "pytest": ["--no-cov", *[n for n in names if n in whole]]}
    after, why = suite(tree, box, chosen, "after")
    every, _ = suite(tree, box, spec, "again")
    sh("git", "checkout", "-q", "--", ".", cwd=tree)
    if after is None:
        raise SystemExit(why)
    for i, name in enumerate(names):
        said = f"{whole.get(name, 'not run')} before, {after.get(name, 'gone')} after"
        print(f"{i + 1}. {name.rpartition('/')[2]}: {said}")
    failing = noticed(whole, every)
    missed = [t for t in failing if t not in names]
    print(
        f"\n{len(failing)} of {len(whole)} tests fail in the whole suite;"
        f" the suggestions hold {len(failing) - len(missed)} of them."
    )
    for name in missed:
        print("not suggested:", name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["find", "run", "report", "walk", "clean"])
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--candidates", type=int, default=25)
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--repo", default="jazzband/django-payments")
    parser.add_argument("--commit", default="21e88cd4d17779dc1b828a770a48bfd52337376d")
    parser.add_argument("--function", default="return_event_payload")
    args = parser.parse_args()
    if args.step == "clean":
        shutil.rmtree(WORK, ignore_errors=True)
        return
    {"find": find, "run": run, "report": report, "walk": walk}[args.step](args)


if __name__ == "__main__":
    main()
