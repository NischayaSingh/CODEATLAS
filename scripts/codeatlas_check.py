"""Tries the three AI buttons of AI Impact on the code of CodeAtlas itself.

    python scripts/codeatlas_check.py                 shows and scores what was kept
    python scripts/codeatlas_check.py --ai --most 30  asks the model that is set up first

- Detect impact with AI: 12 edits, whose effect is known because both versions were run.
- Write this test with AI: a test for each of those that changes something. It is shown,
  to be read. Only with --run is it run on the original, where it has to pass, and on the
  edited code, where it has to fail.
- Fix with AI: 8 drafts that went wrong. A repair is right if it ends with the code that
  was there before.

What a model wrote is never run unless a person asks for it with --run. Then it runs in a
copy that is thrown away, without a network, without the right to write anywhere else, and
without this shell's keys. That needs the sandbox of macOS.

What each provider said is kept in edit_accuracy/codeatlas-NAME.json. The answers of
Copilot to the first question are those of edit_accuracy.py.
"""

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import edit_accuracy as edits
from codeatlas.analysis import wording
from codeatlas.analysis.detect import Detection, detect
from codeatlas.analysis.mending import mend
from codeatlas.analysis.newtest import Predicted, write_test
from codeatlas.analysis.versus import grade_model
from deletion_accuracy import ROOT, projects, surroundings

GAP, LINK = "backend/codeatlas/indexing/coverage.py", "frontend/src/lib/link.ts"
# How long a provider may ask us to wait, and how often.
LONGEST_WAIT, MOST_WAITS = 180, 8

BROKEN = {
    "The first lines of a function are deleted, and the rest is left": (
        GAP,
        'def gap(skipped, files):\n    """A warning when the unread files are a real '
        'share of the project."""\n    from .engine import ADAPTERS\n',
        "",
    ),
    "A closing bracket is lost": (
        GAP,
        ".lower() for p in paths)",
        ".lower() for p in paths",
    ),
    "An import is deleted, and what it brought is still used": (
        GAP,
        "from pathlib import PurePosixPath\n",
        "",
    ),
    "A function is deleted, and it is still called": (
        GAP,
        re.compile(r"def unread\(skipped\):.*?\n\n\n(?=def )", re.S),
        "",
    ),
    "The line that works out a value is deleted, and the value is still used": (
        GAP,
        "    rest = sum(skipped.values()) - sum(list(skipped.values())[:4])\n",
        "",
    ),
    "The first line of a function is deleted (TypeScript)": (
        LINK,
        "export function writeLink(link: Link) {\n",
        "",
    ),
    "A quote is lost (TypeScript)": (LINK, 'return "#home";', 'return "#home;'),
    "A constant is deleted, and other files import it (TypeScript)": (
        LINK,
        'export const HOME: Link = { repo: "", view: "", at: "" };\n',
        "",
    ),
}


class Enough(Exception):
    pass


class Asking:
    """Asks the model, and waits where a provider allows so many words a minute."""

    def __init__(self, most):
        self.most, self.used = most, 0

    def __call__(self, says, prompt, review=None, **more):
        for _ in range(MOST_WAITS):
            if self.used >= self.most:
                raise Enough
            self.used += 1
            try:
                return wording.complete(says, prompt, review=review, **more)
            except Exception as exc:
                wait = wording.pause(exc)
                if not 0 < wait <= LONGEST_WAIT:
                    raise
                self.used -= 1
                print(f"   waiting {wait} s for the limit of the provider", flush=True)
                time.sleep(wait + 1)
        raise TimeoutError


def broke(sources, title):
    path, old, new = BROKEN[title]
    text = sources[path]
    made = (
        old.sub(new, text, count=1)
        if isinstance(old, re.Pattern)
        else text.replace(old, new, 1)
    )
    if made == text:
        sys.exit(f"{title}: {path} has changed, so this draft cannot be made any more")
    return {path: made}


def bare(path, text):
    """Code without its layout and comments, and without the order of its functions."""
    if path.endswith(".py"):
        try:
            return sorted(ast.dump(n) for n in ast.parse(text).body)
        except SyntaxError:
            return None
    return re.sub(
        r"\s+", "", re.sub(r"/\*.*?\*/|^\s*//[^\n]*", "", text, flags=re.S | re.M)
    )


# Running what it wrote ------------------------------------------------------


def fenced(command, folder, env):
    """Runs a command that can reach and change nothing but one folder."""
    if not (box := shutil.which("sandbox-exec")):
        sys.exit("What a model wrote is only run in the sandbox of macOS")
    home, folder = Path.home(), folder.resolve()
    hidden = [
        home / n for n in (".ssh", ".config", ".aws", ".netrc", ".claude", ".npmrc")
    ]
    hidden += [home / "Library" / "Keychains", *ROOT.glob(".env*"), ROOT / ".codeatlas"]
    rules = "(version 1)(allow default)(deny network-outbound (remote ip))"
    rules += '(deny file-write*)(allow file-write* (subpath "/dev")'
    rules += f'(subpath "{folder}"))'
    rules += "".join(f'(deny file-read* (subpath "{p}"))' for p in hidden)
    try:
        return subprocess.run(
            [box, "-p", rules, *map(str, command)],
            cwd=folder,
            env={**env, "TMPDIR": str(folder)},
            capture_output=True,
            text=True,
            timeout=180,
        )
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            command, 124, str(exc.stdout or ""), "Timeout"
        )


def outcome(folder, path):
    """passes, fails (what it expects is not so), or an error before that."""
    env = surroundings(projects()["CodeAtlas"], folder)
    (folder / "home").mkdir(exist_ok=True)
    env["HOME"] = str(folder / "home")
    if path.endswith(".py"):
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        done = fenced([*command, path], folder, env)
        if not done.returncode:
            return "passes", ""
        said = done.stdout + done.stderr
        why = re.findall(r"^E\s+(.*)$", said, re.M)
        return ("fails" if done.returncode == 1 else "error"), (why or [said[-300:]])[0]
    # The command that the app gives uses tsx, which is not installed here. The bundler
    # of Vite reads TypeScript the same way.
    modules = ROOT / "frontend" / "node_modules"
    env["NODE_PATH"] = str(modules)
    out = folder / "made.test.mjs"
    made = fenced(
        [
            modules / ".bin" / "esbuild",
            path,
            "--bundle",
            "--platform=node",
            "--format=esm",
        ]
        + [f"--outfile={out}", "--log-level=error", "--packages=external"],
        folder,
        env,
    )
    if made.returncode:
        return "error", made.stderr[:300]
    link = folder / "node_modules"
    if not link.exists():
        link.symlink_to(modules)
    done = fenced([shutil.which("node"), "--test", out], folder, env)
    said = done.stdout + done.stderr
    if not done.returncode:
        return "passes", ""
    why = re.search(r"((?:\w*Error)\b.*)", said)
    kind = "fails" if "AssertionError" in said or "ERR_ASSERTION" in said else "error"
    return kind, why[1][:300] if why else said[-300:]


def tried(folder, path, code, texts, sources):
    """What the test does with the original, and with the edit."""
    (folder / path).write_text(code)
    first = outcome(folder, path)
    for p, t in texts.items():
        (folder / p).write_text(t)
    second = outcome(folder, path)
    for p in texts:
        (folder / p).write_text(sources[p])
    (folder / path).unlink()
    return {"original": first, "edited": second}


# The three questions ---------------------------------------------------------


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--ai", action="store_true", help="ask the model")
    options.add_argument("--most", type=int, default=30, help="questions at the most")
    options.add_argument("--of", default="", help="the provider whose answers to show")
    options.add_argument("--only", choices=("detect", "tests", "fixes"), default="")
    options.add_argument("--run", action="store_true", help="run the tests it wrote")
    given = options.parse_args()
    name = given.of or (wording.model() or "copilot").partition("/")[0]
    if given.ai and not wording.model():
        sys.exit("No model is set up. See docs/SETUP.md.")
    file = edits.HERE / f"codeatlas-{name}.json"
    kept = json.loads(file.read_text()) if file.exists() else {}
    for part in ("detect", "tests", "fixes"):
        kept.setdefault(part, {})
    if name == "copilot":
        said = json.loads(edits.ANSWERS.read_text())
        kept["detect"] = {k: v[-1] for k, v in said.items() if k.startswith("ca-")}
    asking = Asking(given.most)

    def keep(part, key, answer):
        answer["asked"] = datetime.now(UTC).isoformat(timespec="seconds")
        for r in answer.get("repairs", ()):
            for f in r["files"]:
                f.pop("rows", None)
        answer.pop("versus", None)
        answer.pop("syntax", None)
        answer["sent"] = len(answer["sent"])
        kept[part][key] = answer
        shown = {k: v for k, v in kept.items() if k != "detect" or name != "copilot"}
        file.write_text(json.dumps(shown, indent=1, ensure_ascii=False) + "\n")
        print(f"   {key}: {answer['status']}", flush=True)

    cases = [c for c in edits.CASES if c.project == "codeatlas"]
    with tempfile.TemporaryDirectory() as directory:
        home = Path(directory).resolve()
        rows = edits.prepared(cases, home)
        g = rows[0]["graph"]
        if given.ai:
            print("Asking", wording.destination(), flush=True)
            try:
                for r in rows if given.only in ("", "detect") else []:
                    if r["case"].id not in kept["detect"]:
                        found = detect(g, r["texts"], asking)
                        if asking.used >= asking.most and found.status == "unavailable":
                            raise Enough
                        if found.status == "unavailable":
                            print("  ", r["case"].id, found.note)
                            continue
                        keep("detect", r["case"].id, found.model_dump())
                for r in rows if given.only in ("", "tests") else []:
                    said = kept["detect"].get(r["case"].id)
                    if not said or not said["findings"] or not r["key"].changes:
                        continue
                    if r["case"].id in kept["tests"]:
                        continue
                    wanted = said["findings"][0]["recommended_test"]
                    p = Predicted(
                        path=next(iter(r["texts"])),
                        **{k: wanted[k][:2000] for k in ("input", "before", "after")},
                        name=wanted["name"][:300],
                    )
                    made = write_test(g, r["texts"], p, asking)
                    if asking.used >= asking.most and made.status == "unavailable":
                        raise Enough
                    if made.status == "unavailable":
                        print("  ", r["case"].id, made.note)
                        continue
                    keep("tests", r["case"].id, made.model_dump())
                for title in BROKEN if given.only in ("", "fixes") else []:
                    if title in kept["fixes"]:
                        continue
                    fixed = mend(g, broke(g.sources, title), (), asking)
                    if asking.used >= asking.most and fixed.status == "unavailable":
                        raise Enough
                    if fixed.status == "unavailable":
                        print("  ", title, "-", fixed.note)
                        continue
                    keep("fixes", title, fixed.model_dump())
            except (Enough, TimeoutError):
                print("The limit of questions is reached")
            print(asking.used, "questions were asked")
        report(kept, rows, g, home, given.run)


def report(kept, rows, g, home, run):
    print("\nDetect impact with AI")
    right = 0
    for r in rows:
        said = kept["detect"].get(r["case"].id)
        if not said:
            print(f"   not asked  {r['case'].title}")
            continue
        grade = grade_model(g, Detection(**{**said, "sent": []}), r["key"], r["itself"])
        good = edits.right_in_all(grade, r["key"])
        right += good
        print(f"   {'right' if good else 'WRONG'}  {r['case'].title}")
        if not good:
            print("        ", edits.graded(grade, r["key"])[:300])
    print(f"   {right} of {len(kept['detect'])}")

    print("\nWrite this test with AI")
    good, folder = 0, edits.copy_of("codeatlas", home / "run") if run else None
    for r in rows:
        said = kept["tests"].get(r["case"].id)
        if not said:
            continue
        if said["status"] != "answered":
            print(f"   not shown  {r['case'].title}: {said['rejected']}")
            continue
        if not run:
            print(f"   not run  {r['case'].title}: {said['path']}")
            print("        ", said["run"])
            continue
        ran = tried(folder, said["path"], said["code"], r["texts"], g.sources)
        works = ran["original"][0] == "passes" and ran["edited"][0] != "passes"
        good += works
        print(f"   {'works' if works else 'DOES NOT WORK'}  {r['case'].title}")
        print(f"         original: {' '.join(ran['original'])[:220]}")
        print(f"         edited:   {' '.join(ran['edited'])[:220]}")
        if said["rejected"]:
            print("         second try, as", "; ".join(said["rejected"])[:200])
    if run:
        print(f"   {good} of {len(kept['tests'])}")

    print("\nFix with AI")
    good = 0
    for title in BROKEN:
        if not (said := kept["fixes"].get(title)):
            continue
        texts = broke(g.sources, title)
        fits = False
        if said["repairs"]:
            now = {
                **texts,
                **{f["path"]: f["text"] for f in said["repairs"][0]["files"]},
            }
            fits = all(bare(p, t) == bare(p, g.sources[p]) for p, t in now.items())
        good += fits
        shown = (
            "right" if fits else "ANOTHER CODE" if said["repairs"] else "none offered"
        )
        print(f"   {shown}  {title}")
        if not fits:
            print("        ", [r["title"] for r in said["repairs"]], said["rejected"])
    print(f"   {good} of {len(kept['fixes'])}")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    main()
