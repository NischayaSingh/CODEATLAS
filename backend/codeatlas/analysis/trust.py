"""Which of the two answers to go by for one edit, and what that rests on.

They are not good at the same things. The rules look up every use of some code, so they
know what does not fit any more. They do not follow values, so they cannot tell whether a
result changes. A model can, and it overlooks places. So it depends on the kind of the
edit. How often each was right about edits of that kind was measured, by running them:
scripts/edit_accuracy.py and scripts/deletion_accuracy.py. A test holds these sentences
against the saved scores, so they cannot say more than was measured.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field

from ..accuracy import deletions, track

RULES, MODEL = "Go by the static analysis for this edit.", "Go by the AI for this edit."
# A name or an import that is not there is a thing that the rules look up.
MISSING = r"\b(?:ImportError|ModuleNotFoundError|NameError)\b|cannot (?:be )?import"


class Preferred(BaseModel):
    side: Literal["rules", "model", "neither"]
    # What the edit is like: it cannot be read, something no longer fits, nothing that
    # runs was changed, or everything fits and a result may change.
    kind: Literal["unread", "broken", "quiet", "behaviour"]
    says: str
    why: str
    # What was measured for edits like it. Not about this one.
    record: list[str] = Field(default_factory=list)


def count(n, one):
    return f"{n} {one}" + ("" if n == 1 else "s")


def kind_of(a):
    if a.syntax.errors:
        return "unread"
    if a.breaks or any(not s.late for s in a.unloaded):
        return "broken"
    return "quiet" if all(e.quiet for e in a.edits) else "behaviour"


def record(kind):
    """How often each side was right about edits of this kind to large projects."""
    found, said = track(), []
    for k in found.kinds if found else ():
        if k.kind != kind or not k.scores or not k.scores[0].model_of:
            continue
        for s in k.scores:
            if s.rules is not None:
                said.append(
                    f"{s.asks}: static analysis {s.rules} of {s.rules_of}, "
                    f"AI {s.model} of {s.model_of}."
                )
        said.insert(
            0, f"Measured with {count(k.edits, 'edit')} like this to large projects."
        )
    taken = deletions()
    if kind == "broken" and taken:
        all_of = sum(p.deletions for p in taken.projects)
        exact = sum(p.exact for p in taken.projects)
        said.append(
            f"For {exact} of {all_of} pieces of code taken out of "
            f"{len(taken.projects)} real projects, the static analysis named each file "
            "that could not load any more, and no other."
        )
    return said


def broken(a, d, named):
    dead = [s for s in a.unloaded if not s.late]
    what = []
    if a.breaks:
        n = len(a.breaks)
        what.append(
            f"{count(n, 'use')} of this code no longer {'fits' if n == 1 else 'fit'}"
        )
    if dead:
        what.append(f"{count(len(dead), 'file')} cannot load any more")
    why = " and ".join(what)
    why += (
        ". The static analysis looked up each of them in the code, so this is no guess."
        if dead or any(b.sure for b in a.breaks)
        else ", as far as names can tell. That is likely and not certain."
    )
    if not d:
        return why + " The AI can add what somebody will notice of it."
    if d.status != "findings":
        return why + (
            " The AI did not see it."
            if d.status == "none"
            else " The AI could not tell."
        )
    return why + (
        " The AI names none of these places, so read its answer only for what somebody "
        "will notice."
        if named == "rules"
        else " The AI names fewer of these places. Read its answer for what somebody "
        "will notice."
        if named == "part"
        else " Read the AI answer for what somebody will notice of it."
    )


def behaviour(a, d):
    """Everything still fits. Whether a result changes is for whoever follows values."""
    fits = "Every known use still fits. "
    if not d:
        return (
            "model",
            "Ask the AI about this edit.",
            fits
            + "Whether a result changes depends on values, and the static analysis "
            "does not follow those. It shows what is connected with the edit.",
        )
    if d.status not in ("findings", "none"):
        way = (
            "Run the tests listed." if a.tests else "No test reaches it, so try it out."
        )
        return (
            "neither",
            "Neither can tell for this edit.",
            "The AI has no answer that holds up, and the static analysis does not "
            "follow values. " + way,
        )
    if not d.findings:
        return (
            "model",
            MODEL,
            fits + "The static analysis counts every changed line and cannot tell "
            "whether the result stays the same. The AI followed the values and expects "
            "no change. That is its opinion, so run a test.",
        )
    if a.complete and all(
        re.search(MISSING, f"{f.change} {f.after}", re.I) for f in d.findings
    ):
        return (
            "rules",
            RULES,
            "The AI expects a missing name or import. The static analysis looked up "
            "every use and import, and all of them still fit. A test can tell.",
        )
    held = any(not f.doubts for f in d.findings)
    return (
        "model",
        MODEL if held else "Go by the AI for this edit, once you have checked it.",
        fits
        + "What changes is a result, and only the AI followed the values. "
        + ("" if held else "Not all of what it says was found in the code. ")
        + "The static analysis lists all code that is connected, so use it to see "
        "what else to check.",
    )


def preferred(a, d=None, named=""):
    """Which side to go by. `d` is the answer of the model, if it was asked, and `named`
    says whether it names the uses that no longer fit."""
    kind = kind_of(a)
    if kind == "unread":
        side, says = "rules", RULES
        why = (
            "It has a syntax error, so that code cannot run. A parser found it, and "
            "it knows the line and what cannot load because of it."
        )
        if d and d.findings:
            why += " Read the AI answer for what somebody will notice of it."
        elif not d:
            why += " The AI can add what somebody will notice of it."
    elif kind == "broken":
        side, says, why = "rules", RULES, broken(a, d, named)
    elif kind == "quiet":
        side, says = "rules", RULES
        why = (
            "Nothing that runs was changed, only such things as comments, the layout or "
            "type hints."
        )
        if d and d.findings:
            why += " The AI says otherwise, so look at the lines that it cites."
    else:
        side, says, why = behaviour(a, d)
    return Preferred(side=side, kind=kind, says=says, why=why, record=record(kind))
