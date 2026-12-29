"""How often "Fix with AI" repairs a draft that went wrong.

    python scripts/repair_accuracy.py --times 2     asks until each has 2 answers
    python scripts/repair_accuracy.py --afresh      forgets the answers first
    python scripts/repair_accuracy.py --save        keeps the score for the app

The drafts are in edit_accuracy/broken.py, with the code that a good repair ends with.
What the model suggests is compared with that as parsed code, and never run. It is asked
through the code behind the button, so a suggestion counts only if the app would have
offered it: the parser reads it, and every use that is known fits.
"""

import argparse
import ast
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from codeatlas.accuracy import HERE as SAVED
from codeatlas.analysis.mending import mend
from codeatlas.indexing.engine import index
from edit_accuracy import ASIDE, HERE, copy_of, edited

# edit_accuracy makes this folder one that can be imported from, so it comes first.
from broken import BROKEN  # isort: skip

ANSWERS = HERE / "repairs.json"


def code(sources):
    """The project as parsed code, without layout and comments."""
    return {p: ast.dump(ast.parse(t)) for p, t in sources.items() if p.endswith(".py")}


def right(g, case, files):
    """Whether a repair ends with code that was accepted."""
    drafts = edited(g.sources, case)
    result = code({**g.sources, **drafts, **{f["path"]: f["text"] for f in files}})
    return any(
        result == code({**g.sources, **edited(g.sources, case._replace(edits=edits))})
        for edits in case.accepted
    )


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--times", type=int, default=0, help="answers for each draft")
    options.add_argument("--afresh", action="store_true", help="forget the answers")
    options.add_argument("--project", default="", help="the drafts of one project")
    options.add_argument("--save", action="store_true", help="keep the score")
    given = options.parse_args()
    cases = [c for c in BROKEN if given.project in ("", c.project)]
    answers = json.loads(ANSWERS.read_text()) if ANSWERS.exists() else {}
    if given.afresh:
        answers = {k: v for k, v in answers.items() if k not in {c.id for c in cases}}
    with tempfile.TemporaryDirectory() as directory:
        graphs = {
            name: index(copy_of(name, Path(directory) / name), persist=False)
            for name in {c.project for c in cases}
        }
    writing = Lock()

    def ask(case):
        g = graphs[case.project]
        said = mend(g, edited(g.sources, case))
        kept = said.model_dump(exclude={"sent", "syntax"})
        kept["asked"] = datetime.now(UTC).isoformat(timespec="seconds")
        for r in kept["repairs"]:
            for f in r["files"]:
                f.pop("rows")
        with writing:
            answers.setdefault(case.id, []).append(kept)
            ANSWERS.write_text(json.dumps(answers, indent=1, ensure_ascii=False) + "\n")

    todo = [c for c in cases for _ in range(given.times - len(answers.get(c.id, [])))]
    with ThreadPoolExecutor(ASIDE) as pool:
        list(pool.map(ask, todo))

    rows = [(c, judged(graphs[c.project], c, answers.get(c.id, []))) for c in cases]
    for c, grades in rows:
        for a, (first, one) in zip(answers.get(c.id, []), grades, strict=True):
            print(
                f"{c.id:18} {'right' if first else 'second' if one else 'WRONG':7}"
                f"{[r['title'] for r in a['repairs']]} {a['rejected'] or ''} "
                f"{a['requests']} asked, {a['seconds']} s"
            )
    groups = []
    for name in dict.fromkeys(c.project for c in cases):
        mine = [(c, grades) for c, grades in rows if c.project == name]
        said = [a for c, _ in mine for a in answers.get(c.id, [])]
        groups.append(
            {
                "project": name,
                "unseen": name != "shop",
                "drafts": len(mine),
                "asked": len(said),
                "offered": sum(bool(a["repairs"]) for a in said),
                "first": sum(first for _, grades in mine for first, _ in grades),
                "any": sum(one for _, grades in mine for _, one in grades),
            }
        )
        print(groups[-1])
    if given.save:
        save(rows, groups, answers)


def judged(g, case, said):
    """For each answer, whether the first repair is right, and whether any is."""
    grades = []
    for a in said:
        good = [right(g, case, r["files"]) for r in a["repairs"]]
        grades.append((bool(good) and good[0], any(good)))
    return grades


def save(rows, groups, answers):
    if len(rows) != len(BROKEN) or not all(grades for _, grades in rows):
        sys.exit("Not saved: these are not the answers for all drafts")
    said = [a for c, _ in rows for a in answers[c.id]]
    used = Counter(a["answered_by"] for a in said if a["answered_by"])
    kept = {
        "measured_on": max(a["asked"] for a in said)[:10],
        "model": Counter(a["model"] for a in said).most_common(1)[0][0],
        "answered_by": ", ".join(name for name, _ in used.most_common()),
        "groups": groups,
        "drafts": [
            {
                "title": c.title,
                "unseen": c.project != "shop",
                "asked": len(grades),
                "first": sum(first for first, _ in grades),
            }
            for c, grades in rows
        ],
    }
    text = json.dumps(kept, indent=1, ensure_ascii=False)
    (SAVED / "repairs.json").write_text(text + "\n")
    print("Saved in", SAVED / "repairs.json")


if __name__ == "__main__":
    main()
