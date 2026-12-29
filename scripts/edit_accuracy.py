"""How often the AI and the static analysis are right about an edit.

    python scripts/edit_accuracy.py                    runs the edits, asks no model
    python scripts/edit_accuracy.py --project networkx codeatlas
    python scripts/edit_accuracy.py --ai --times 3     asks until each has 3 answers
    python scripts/edit_accuracy.py --ai --afresh      forgets the answers first
    python scripts/edit_accuracy.py --save             keeps the scores for the app

Each edit in edit_accuracy/cases.py is made in a copy of a small project. The original
and the edited copy then get the same inputs, and where their answers differ is the
truth that both sides are held to. Neither side sees it.

Two of the projects are small and were written for this. Five are large: CodeAtlas itself
and four libraries that its setup installs. So all of them may be run here. The code of
projects that somebody indexes never is.

The model is asked through the code behind "Detect impact with AI", with nothing added.
Each question is a new one that knows nothing of the others. What it said is kept in
edit_accuracy/answers.json, so scoring again costs no question.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from codeatlas.accuracy import HERE as SAVED
from codeatlas.accuracy import Known, text_key
from codeatlas.analysis import wording
from codeatlas.analysis.detect import INSTRUCTIONS, Detection, detect
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.analysis.trust import kind_of
from codeatlas.analysis.versus import edited as edited_code
from codeatlas.analysis.versus import grade_model, grade_rules
from codeatlas.indexing.engine import index
from codeatlas.indexing.samples import SAMPLES, unpack

HERE = Path(__file__).parent / "edit_accuracy"
ANSWERS = HERE / "answers.json"
# How many questions are asked at the same time.
ASIDE = 3
sys.path.insert(0, str(HERE))

import cases
from deletion_accuracy import copy_of as copy_large
from deletion_accuracy import projects
from large import CODEATLAS, NETWORKX
from libraries import HUGGINGFACE, PYGMENTS, SQLALCHEMY

CASES = [
    *cases.CASES,
    *NETWORKX,
    *CODEATLAS,
    *SQLALCHEMY,
    *PYGMENTS,
    *HUGGINGFACE,
]
# Whether a project was kept back until the question to the model was final. Large ones
# go first, as they tell more about the projects that people have.
PROJECTS = {
    "networkx": True,
    "codeatlas": True,
    "sqlalchemy": True,
    "pygments": True,
    "hub": True,
    "lending": True,
    "shop": False,
}
# What the project is called in scripts/deletion_accuracy.py.
LARGE = {
    "networkx": "networkx",
    "codeatlas": "CodeAtlas",
    "sqlalchemy": "SQLAlchemy",
    "pygments": "Pygments",
    "hub": "Hugging Face Hub",
}
# An answer to an earlier wording of the question says less about today's.
QUESTION = hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:12]


def copy_of(name, folder):
    if name in LARGE:
        copy_large(projects()[LARGE[name]], folder)
    elif name == "shop":
        folder.mkdir()
        unpack(SAMPLES["sample-shop"], folder)
    else:
        shutil.copytree(HERE / name, folder)
    return folder


def observed(folder, name):
    """What the project in this folder answers to every input."""
    paths = [str(folder), str(folder / "backend")]
    more = {}
    if name == "codeatlas":
        modules = HERE.parent.parent / "frontend" / "node_modules"
        more = {
            "NODE": shutil.which("node") or "",
            "TYPESCRIPT": str(modules / "typescript" / "lib" / "typescript.js"),
            # It asks Git which files there are.
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        }
    done = subprocess.run(
        [sys.executable, str(HERE / f"observe_{name}.py")],
        cwd=folder,
        # Nothing of this shell, such as the key of a provider, is needed there.
        env={
            "PYTHONPATH": os.pathsep.join(paths),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": "",
            **more,
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    if done.returncode:
        sys.exit(done.stderr)
    return json.loads(done.stdout)


def edited(sources, case):
    texts = {}
    for path, old, new in case.edits:
        text = texts.get(path, sources[path])
        if text.count(old) != 1:
            sys.exit(f"{case.id}: {old!r} is in {path} {text.count(old)} times")
        texts[path] = text.replace(old, new)
    return texts


def truth(before, after):
    """Where two versions differ, as they were seen to."""
    examples = [
        {"entry": entry, "input": given, "before": was, "after": after[entry][given]}
        for entry, seen in before.items()
        for given, was in seen.items()
        if was != after[entry][given]
    ]
    return {
        "places": sorted(before),
        "changes": bool(examples),
        "entries": sorted({e["entry"] for e in examples}),
        "tried": sum(map(len, before.values())),
        "differing": len(examples),
        "examples": examples,
    }


def prepared(cases, directory):
    """Every edit with what running it showed and what the rules say about it."""
    projects, rows = {}, []
    for name in dict.fromkeys(c.project for c in cases):
        folder = copy_of(name, directory / name)
        projects[name] = (index(folder, persist=False), observed(folder, name))
    for case in cases:
        g, before = projects[case.project]
        texts = edited(g.sources, case)
        folder = copy_of(case.project, directory / case.id)
        for path, text in texts.items():
            (folder / path).write_text(text)
        found = truth(before, observed(folder, case.project))
        if found["changes"] != bool(case.when):
            sys.exit(f"{case.id}: its key does not fit what running it showed")
        key = Known(
            id=case.id,
            title=case.title,
            when=case.when,
            before=case.before,
            after=case.after,
            **found,
        )
        a = analyse(g, [Draft(path=p, text=t) for p, t in texts.items()])
        rows.append(
            {
                "case": case,
                "graph": g,
                "texts": texts,
                "key": key,
                "rules": grade_rules(g, a, key),
                "kind": kind_of(a),
                "itself": edited_code(g, a),
            }
        )
    return rows


def ask(rows, answers, times, most):
    """Asks until each edit has so many answers, a few at a time.

    `most` is the end of it, as a plan for a model has a number of requests a month. An
    answer that has to be asked for twice counts twice.
    """
    keeping, used = Lock(), []

    def counted(says, prompt, review=None, **more):
        with keeping:
            if len(used) >= most:
                raise RuntimeError(f"{most} questions were asked, which is the limit")
            used.append(1)

        def look(reply):
            wrong = review(reply) if review else ""
            if wrong:
                with keeping:
                    used.append(1)
            return wrong

        return wording.complete(says, prompt, review=look, **more)

    def one(row):
        said = detect(row["graph"], row["texts"], counted)
        if said.status == "unavailable":
            return f"{row['case'].id}: {said.note}"
        answer = {
            "asked": datetime.now(UTC).isoformat(timespec="seconds"),
            "question": QUESTION,
            **said.model_dump(exclude={"syntax", "versus"}),
        }
        # Which code was sent is enough. The code itself is beside this script.
        answer["sent"] = [
            f"{s['version']} {s['path']}:{s['first']}-{s['last']}"
            for s in answer["sent"]
        ]
        with keeping:
            answers.setdefault(row["case"].id, []).append(answer)
            ANSWERS.write_text(json.dumps(answers, indent=1, ensure_ascii=False) + "\n")
        return ""

    todo = [
        row
        for n in range(times)
        for row in rows
        if len(answers.get(row["case"].id, [])) <= n
    ]
    with ThreadPoolExecutor(max_workers=ASIDE) as pool:
        for trouble in filter(None, pool.map(one, todo)):
            print("No answer to", trouble)
    print(len(used), "questions were asked")


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--ai", action="store_true", help="ask the model")
    options.add_argument("--times", type=int, default=1, help="answers for each edit")
    options.add_argument("--most", type=int, default=100, help="questions at the most")
    options.add_argument("--afresh", action="store_true", help="forget the answers")
    options.add_argument("--only", nargs="*", default=[], help="only these edits")
    options.add_argument("--project", nargs="*", default=[], choices=PROJECTS)
    options.add_argument("--save", action="store_true", help="keep the scores")
    options.add_argument("--quiet", action="store_true", help="only the totals")
    chosen = options.parse_args()
    if chosen.ai and not wording.model():
        sys.exit("No model is set up. See docs/SETUP.md.")
    answers = json.loads(ANSWERS.read_text()) if ANSWERS.is_file() else {}
    cases = [
        c
        for c in CASES
        if (not chosen.only or c.id in chosen.only)
        and (not chosen.project or c.project in chosen.project)
    ]
    with tempfile.TemporaryDirectory() as directory:
        rows = prepared(cases, Path(directory))
        if chosen.ai:
            if chosen.afresh:
                for case in cases:
                    answers.pop(case.id, None)
            ask(rows, answers, chosen.times, chosen.most)
    for row in rows:
        row["answers"] = [
            (
                a,
                grade_model(
                    row["graph"],
                    Detection(**{**a, "sent": []}),
                    row["key"],
                    row["itself"],
                ),
            )
            for a in answers.get(row["case"].id, [])
        ]
        if not chosen.quiet:
            tell(row)
    groups = summed(rows)
    for group in groups:
        print(f"\n{group['project']}, {group['files']} files", end="")
        print(f", {group['edits']} edits", end="")
        print(", kept back until the question was final" if group["unseen"] else "")
        if group["answers"] and not group["current"]:
            print("  The model was asked with an earlier wording of the question")
        for s in group["scores"]:
            rules = "says nothing" if s["rules"] is None else out_of(s, "rules")
            print(f"  {s['asks']:56} AI {out_of(s, 'model'):10} rules {rules}")
    for k in by_kind(rows):
        print(f"\nLarge projects, {k['kind']}: {k['edits']} edits")
        for s in k["scores"]:
            print(
                f"  {s['asks']:56} AI {out_of(s, 'model'):10} rules {out_of(s, 'rules')}"
            )
    if chosen.save:
        save(rows, groups)


def out_of(score, side):
    return f"{score[side]} of {score[side + '_of']}"


def tell(row):
    case, key = row["case"], row["key"]
    print(f"\n{case.id}: {case.title}")
    if key.changes:
        print(f"   run     differs for {key.differing} of {key.tried} inputs", end="")
        print(" in", ", ".join(key.entries))
        for e in key.examples[:2]:
            print(f"           {e.entry}, {e.input}:")
            print(f"             {e.before}\n             {e.after}")
    else:
        print(f"   run     the same for all {key.tried} inputs")
    print("   rules  ", graded(row["rules"], key))
    for answer, grade in row["answers"]:
        print(f"   AI      {graded(grade, key)}")
        print(
            f"     {answer['answered_by']}, {answer['seconds']} s: {answer['status']}"
        )
        if answer["reason"]:
            print("      ", answer["reason"])
        for f in answer["findings"]:
            print("      -", f["change"])
            for part in ("trigger", "before", "after", "affected_workflow"):
                print(f"          {part}: {f[part]}")
            for part in ("also_affected", "unknowns", "doubts"):
                if f[part]:
                    print(f"          {part}: {f[part]}")
        for left_out in answer["rejected"]:
            print("       left out:", left_out)


def graded(grade, key):
    said = {k: v for k, v in grade.model_dump().items() if v is not None and v != []}
    return ("RIGHT " if right_in_all(grade, key) else "WRONG ") + str(said)


def scored(rows, whole):
    """What both sides got right, question by question, over some edits.

    The rules say the same each time. So that both can be read side by side, they are
    counted once for each answer of the model. Where the model was not asked about every
    edit, only the rules are counted, as some of the answers would not be a sample.
    """
    told = [
        (r["rules"], grade, r["key"])
        for r in rows
        for grade in ([g for _, g in r["answers"]] if whole else [None])
    ]
    real = [x for x in told if x[2].changes]
    same = [x for x in told if not x[2].changes]

    def score(asks, of, right, compared=True):
        return {
            "asks": asks,
            "model": sum(right(model) for _, model, _ in of if model),
            "model_of": len(of) if whole else 0,
            "rules": sum(right(rules) for rules, _, _ in of) if compared else None,
            "rules_of": len(of) if compared else None,
        }

    def verdict(grade):
        return grade.verdict is True

    def outcome(grade):
        return grade.outcome is True

    def places(grade):
        return not grade.missed and not grade.wrong

    return {
        "changes": score("Sees that something changes", real, verdict),
        "same": score("Sees that nothing changes", same, verdict),
        "either": score("Knows whether anything changes", told, verdict),
        "outcome": score(
            "Names an input, and what happens before and after",
            real,
            outcome,
            compared=False,
        ),
        "places": score("Names each affected place, and no other", told, places),
    }


def summed(rows):
    """The scores of each project."""
    groups = []
    for name in (p for p in PROJECTS if any(r["case"].project == p for r in rows)):
        here = [r for r in rows if r["case"].project == name]
        whole = all(r["answers"] for r in here)
        asked = [a for r in here for a, _ in r["answers"] if whole]
        found = scored(here, whole)
        groups.append(
            {
                "project": name,
                "unseen": PROJECTS[name],
                "large": name in LARGE,
                "files": len(here[0]["graph"].sources),
                "edits": len(here),
                "answers": len(asked),
                "asked_on": max((a["asked"][:10] for a in asked), default=""),
                "current": whole and all(a.get("question") == QUESTION for a in asked),
                "scores": [found[k] for k in ("changes", "same", "outcome", "places")],
            }
        )
    return groups


def by_kind(rows):
    """The scores for edits after which something no longer fits, and for the others.

    Over the large projects, as this decides whom the app tells the reader to go by.
    """
    kinds = []
    for kind in ("broken", "behaviour"):
        here = [r for r in rows if r["kind"] == kind and r["case"].project in LARGE]
        found = scored(here, bool(here) and all(r["answers"] for r in here))
        kinds.append(
            {
                "kind": kind,
                "edits": len(here),
                "scores": [found["either"], found["places"]],
            }
        )
    return kinds


def save(rows, groups):
    """What the app shows: the scores, and what was seen for each exact edit."""
    if missing := [r["case"].id for r in rows if not r["answers"]]:
        print(f"The model was not asked about {', '.join(missing)}")
    if len(rows) != len(CASES):
        sys.exit("Not saved: these are not all of the edits")
    whole = {g["project"] for g in groups if g["answers"]}
    counted = [r for r in rows if r["case"].project in whole]
    answers = [a for r in counted for a, _ in r["answers"]]
    used = Counter(a["answered_by"] for a in answers if a["answered_by"])
    kept = {
        "track": {
            "measured_on": max(a["asked"] for a in answers)[:10],
            "model": Counter(a["model"] for a in answers).most_common(1)[0][0],
            "answered_by": ", ".join(name for name, _ in used.most_common()),
            "groups": groups,
            "kinds": by_kind(rows),
            "edits": [
                {
                    "title": r["case"].title,
                    "unseen": PROJECTS[r["case"].project],
                    "large": r["case"].project in LARGE,
                    "changes": r["key"].changes,
                    "asked": len(r["answers"]) * (r in counted),
                    "model": sum(right_in_all(g, r["key"]) for _, g in r["answers"])
                    * (r in counted),
                    "rules": right_in_all(r["rules"], r["key"]),
                }
                for r in sorted(
                    rows, key=lambda r: [*PROJECTS].index(r["case"].project)
                )
            ],
        },
        "known": {
            text_key({**r["graph"].sources, **r["texts"]}): r["key"]
            .model_copy(update={"examples": r["key"].examples[:3]})
            .model_dump()
            for r in rows
            # Nobody has the very text of a large project with one of our edits.
            if r["case"].project not in LARGE
        },
    }
    text = json.dumps(kept, indent=1, ensure_ascii=False)
    (SAVED / "edits.json").write_text(text + "\n")
    print("\nSaved in", SAVED / "edits.json")


def right_in_all(grade, key):
    """Whether everything that a side says about an edit holds."""
    places = not grade.missed and not grade.wrong
    return grade.verdict is True and grade.outcome is not False and places


if __name__ == "__main__":
    main()
