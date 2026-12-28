"""Prove the two-file repair of the sample shop: its test passes, fails, passes again.

The two patches beside this script are applied one after the other to a copy of the shop
in a temporary folder. Its test runs there. That test is part of CodeAtlas, so it may be
run; the code of indexed projects never is. The analysis reads the same three states and
has to say the same. Neither the shop nor any index is written to.
"""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from codeatlas.analysis.drafts import Draft, Watched, analyse, baseline
from codeatlas.indexing.engine import index
from codeatlas.indexing.samples import HERE, SAMPLES, unpack

PATCHES = Path(__file__).parent / "repair_demo"
RULE, CALLER = "shop/payments.py", "shop/checkout.py"
TEST = "tests/test_checkout.py::test_a_large_order_is_refused"


def fingerprint():
    files = [p for p in sorted((HERE / "shop").rglob("*.py"))]
    return hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()


def run(folder):
    """The test in the copy, as (passed, what it failed with)."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST],
        cwd=folder,
        env={**os.environ, "PYTHONPATH": str(folder), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
    )
    wrong = re.search(r"^E\s+(\w+(?:Error|Exception).*)$", done.stdout, re.M)
    return done.returncode == 0, wrong[1] if wrong else ""


def expect(what, holds):
    print(f"   {'ok ' if holds else 'NOT'}  {what}")
    if not holds:
        raise SystemExit(1)


def main():
    untouched = fingerprint()
    with tempfile.TemporaryDirectory() as directory:
        copy = Path(directory) / "sample-shop"
        copy.mkdir()
        unpack(SAMPLES["sample-shop"], copy)
        project = index(copy, persist=False)

        def patched(name):
            subprocess.run(["git", "apply", PATCHES / name], cwd=copy, check=True)

        def look(watch=()):
            """All drafts together, against the project as it was."""
            texts = {p: (copy / p).read_text() for p in (RULE, CALLER)}
            changed = {p: t for p, t in texts.items() if t != project.sources[p]}
            drafts = [Draft(path=p, text=t) for p, t in changed.items()]
            return analyse(project, drafts, watch=watch)

        print("A. The shop as it is")
        passed, _ = run(copy)
        expect(f"{TEST} passes", passed)
        fits = [c for c in baseline(project, RULE).calls if c.verdict == "fits"]
        said = [(c.caller.name, c.target.name, c.call.line) for c in fits]
        expect(f"the call fits: {said}", len(said) == 1)
        expect("no mismatch is reported", not look().breaks)

        print("B. 1-rule.patch: check_payment() asks for a limit")
        patched("1-rule.patch")
        passed, wrong = run(copy)
        expect(f"the test fails: {wrong}", not passed and "'limit'" in wrong)
        first = look()
        (found,) = first.breaks
        expect(f"{found.path}:{found.line}: {found.text}", found.path == CALLER)
        way = [found.trace[0].source.name, *(h.target.name for h in found.trace)]
        expect(" > ".join(way), way[-1] == "POST /orders")
        expect("the test is among those to run", TEST.split("::")[1] in names(first))

        print("C. 2-caller.patch: place_order() passes it")
        patched("2-caller.patch")
        passed, _ = run(copy)
        expect("the test passes", passed)
        ask = Watched(kind=found.kind, caller=found.caller, target=found.target)
        second = look([ask])
        expect("no mismatch is left", not second.breaks and second.complete)
        (gone,) = second.resolved
        expect("the same finding is resolved", gone.id == found.id)
        expect(f"{gone.now.path}:{gone.now.line}: {gone.text}", gone.now.path == CALLER)
        flows = [w.entry.name for w in second.workflows]
        expect(f"still to review: {', '.join(flows)}", flows == ["POST /orders"])
        expect(f"because: {gone.still}", bool(gone.still))
    expect("the sample itself is unchanged", fingerprint() == untouched)
    print(f"Took {first.seconds:.2f} s and {second.seconds:.2f} s to analyse.")


def names(analysis):
    return [t.place.name for t in analysis.tests]


if __name__ == "__main__":
    main()
