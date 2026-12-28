"""One changed character: ask a language model what it does, then let a test decide.

    python scripts/boundary_demo.py                      the test alone
    python scripts/boundary_demo.py --ai                 asks the model first
    python scripts/boundary_demo.py --ai --again 3       three fresh questions
    python scripts/boundary_demo.py --ai --record FILE   keeps all of it

The model is asked through the code behind "Detect impact with AI", with nothing added.
Its replies are printed, and recorded, before any test runs. A miss is a miss: this
script never puts words in its place. The test runs on a copy of the shop in a temporary
folder, with the same assertions each time. The shop is part of CodeAtlas, so it may be
run; the code of indexed projects never is.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from codeatlas.analysis import wording
from codeatlas.analysis.detect import detect
from codeatlas.indexing.engine import index
from codeatlas.indexing.samples import SAMPLES, unpack

HERE = Path(__file__).parent / "boundary_demo"
TEST = "test_payment_limit.py"
RULE = "shop/payments.py"
WAS, NOW = "if total > ONLINE_LIMIT:", "if total >= ONLINE_LIMIT:"
# The rule of the original in other words, so there is still an edit to ask about.
REPAIRED = "if ONLINE_LIMIT < total:"
AT_LIMIT = re.compile(
    r"(?<![\d.,])5,?000(?:\.0+)?(?![\d,]|\.\d*[1-9])"
    r"|(?:==|equals?|equal to|exactly)[^.;]{0,20}ONLINE_LIMIT",
    re.I,
)
REFUSED = re.compile(r"refus|reject|rais|error|exception|den(?:y|ied)|fail", re.I)
TAKEN = re.compile(
    r"accept|allow|sav|succe|creat|proceed|pass|return|\bno (?:error|exception)"
    r"|(?:not|n't) (?:be )?(?:raise|reject|refuse)",
    re.I,
)


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def ask(project, line):
    """One fresh question about the shop with this line in its rule."""
    texts = {RULE: project.sources[RULE].replace(WAS, line)}
    exchanged = []

    def asking(instructions, prompt, **more):
        reply = wording.complete(instructions, prompt, **more)
        exchanged.append({"sent": json.loads(prompt), "reply": reply})
        return reply

    started = now()
    found = detect(project, texts, ask=asking)
    return {
        "line": line,
        "started": started,
        "answered": now(),
        "result": found.model_dump(),
        "exchanged": exchanged,
    }


def checked(run):
    """What can be told of an answer without judgement. Its words are for people."""
    best = {"names the exact limit": False}
    for f in run["result"]["findings"]:
        test = f["recommended_test"]
        found = {
            "names the exact limit": bool(AT_LIMIT.search(f["trigger"])),
            "taken before, refused after": bool(
                TAKEN.search(f["before"]) and REFUSED.search(f["after"])
            ),
            "names the order route": "/orders" in f["affected_workflow"]
            or "create_order" in f["affected_workflow"],
            "recommends a test at the limit": bool(AT_LIMIT.search(test["input"])),
            "all it cites was found": not f["doubts"],
        }
        if sum(found.values()) > sum(best.values()):
            best = found
    return best


def tell(run):
    r = run["result"]
    print(f"   {r['status']} from {r['model']}, {r['requests']} request(s), ", end="")
    print(f"{r['seconds']} s, answered {run['answered']}")
    for text in (r["reason"], r["note"], *r["rejected"]):
        if text:
            print("   -", text)
    for f in r["findings"]:
        label = "hypothesis" if f["doubts"] else "prediction, quotes checked"
        print(f"\n   AI {label}: {f['change']}")
        for key in ("trigger", "before", "after", "affected_workflow"):
            print(f"     {key + ':':19}{f[key]}")
        for s in f["call_path"]:
            print(f"     {s['caller']} > {s['callee']}   {s['path']}:{s['line']}")
        for c in f["evidence"]:
            print(f"     {c['version']:9}{c['path']}:{c['line']}   {c['text']}")
        t = f["recommended_test"]
        print(f"     {'test (not run):':19}{t['name']}, input: {t['input']}")
        for u in f["unknowns"]:
            print("     unknown:", u)
        for d in f["doubts"]:
            print("     doubt:", d)
    print()


def run_test(copy, name):
    """The verification test on the copy as it is now."""
    command = ["-m", "pytest", "-v", "-p", "no:cacheprovider", TEST]
    started = now()
    done = subprocess.run(
        [sys.executable, *command],
        cwd=copy,
        # Nothing of this shell, such as the key of a provider, is needed there.
        env={"PYTHONPATH": str(copy), "PYTHONDONTWRITEBYTECODE": "1", "PATH": ""},
        capture_output=True,
        text=True,
    )
    cases = dict(re.findall(r"\[([\w-]+)\] (PASSED|FAILED|ERROR)", done.stdout))
    why = re.findall(r"^E\s+(AssertionError: .*|assert .*)$", done.stdout, re.M)
    print(f"   {name}: ", ", ".join(f"{k} {v}" for k, v in cases.items()))
    for line in why:
        print("      ", line)
    return {
        "version": name,
        "started": started,
        "command": "python " + " ".join(command),
        "passed": done.returncode == 0,
        "cases": cases,
        "why": why,
    }


def expect(what, holds):
    print(f"   {'ok ' if holds else 'NOT'}  {what}")
    if not holds:
        raise SystemExit(1)


def library():
    try:
        return "litellm " + version("litellm")
    except PackageNotFoundError:
        return ""


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--ai", action="store_true", help="ask the model first")
    options.add_argument("--again", type=int, default=1, help="how many times")
    options.add_argument("--record", type=Path, help="a JSON file for all of it")
    chosen = options.parse_args()
    if chosen.ai and not wording.model():
        sys.exit("No model is set up. See 'Groq' in docs/SETUP.md.")
    record = {
        "about": "Detect impact with AI, asked by scripts/boundary_demo.py",
        "model": wording.destination() if chosen.ai else "",
        "library": library(),
        "edit": (HERE / "edit.patch").read_text(),
        "asked": [],
        "tests": [],
    }

    def keep():
        if chosen.record:
            chosen.record.write_text(json.dumps(record, indent=1, ensure_ascii=False))

    with tempfile.TemporaryDirectory() as directory:
        copy = Path(directory) / "sample-shop"
        copy.mkdir()
        unpack(SAMPLES["sample-shop"], copy)
        project = index(copy, persist=False)
        print(f"The rule, {RULE}:8:  {WAS}\nThe edit:                   {NOW}\n")
        if chosen.ai:
            print("A. The model is asked. No test has run yet.")
            for n in range(chosen.again):
                if n:
                    time.sleep(20)  # the provider's limit is counted by the minute
                run = ask(project, NOW)
                run["checked"] = checked(run)
                record["asked"].append(run)
                keep()
                tell(run)
                for what, holds in run["checked"].items():
                    print(f"   {'yes ' if holds else 'MISS'} {what}")
                print()

        print(f"B. The verification test: python -m pytest -v {TEST}")
        (copy / TEST).write_text((HERE / TEST).read_text())
        rule = copy / RULE
        original = rule.read_text()
        tests = record["tests"]
        tests.append(run_test(copy, "original"))
        subprocess.run(["git", "apply", HERE / "edit.patch"], cwd=copy, check=True)
        assert rule.read_text() == original.replace(WAS, NOW)
        tests.append(run_test(copy, "with the edit"))
        rule.write_text(original)
        tests.append(run_test(copy, "restored"))
        rule.write_text(original.replace(WAS, REPAIRED))
        tests.append(run_test(copy, "repaired in other words"))
        keep()
        expect("the original passes", tests[0]["passed"])
        failed = [k for k, v in tests[1]["cases"].items() if v != "PASSED"]
        expect("with the edit, only exactly-at fails", failed == ["exactly-at"])
        expect("it was accepted and is refused now", "refused" in str(tests[1]["why"]))
        expect("restored, it passes again", tests[2]["passed"])
        expect("so does the repair in other words", tests[3]["passed"])

        if chosen.ai:
            print(f"\nC. The model is asked about the repair:  {REPAIRED}")
            time.sleep(20)
            run = ask(project, REPAIRED)
            record["repaired"] = run
            keep()
            tell(run)
            says = {
                "none": "The model reports no change in behaviour any more.",
                "findings": "MISS: the model still reports a change. The test sees none.",
                "rejected": "Nothing it said held up. That does not settle anything.",
                "unavailable": "No answer. That does not settle anything.",
            }
            print("  ", says[run["result"]["status"]])
    if chosen.record:
        print("\nRecorded in", chosen.record)


if __name__ == "__main__":
    main()
