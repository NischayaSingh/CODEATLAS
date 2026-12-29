"""How risky some code or an edit is. Nothing here hands out points.

1. How far would a mistake spread? This was learned: small mistakes were planted in
   copies of CodeAtlas, and its own tests showed what else each of them broke. The
   answer is the share that broke something in several places, among the mistakes in
   code that as many files rely on. scripts/mistake_accuracy.py does the trial. For
   COBOL the batch jobs of a credit card system were run instead, and what was seen was
   which of them come out different: scripts/cobol_accuracy.py.
2. How likely is it that something goes wrong? For an edit that is the share of tested
   edits that changed a result after the same answer of the AI, or of the static analysis
   if the AI was not asked. In the Impact view nobody made an edit yet, so there it is
   taken that one goes wrong.

The score is the one times the other: how likely, times how far. Three things go before
it, because they are known and need no estimate: code that is broken already is at 100,
an edit that changes nothing is at 0, and harm that stays after the repair, such as wrong
stored data, puts the level up by one.
"""

import math
import re
from typing import Literal

from pydantic import BaseModel

from ..accuracy import planted, track

# More of them spread than not, and one in three does.
HIGH, MEDIUM = 50, 33
LEVELS = ("Low", "Medium", "High")
# An answer that refuses somebody. A page that only looks for one is not meant.
REFUSES = re.compile(
    r"""status\(\s*40[13]\b | status(?:_code)?\s*=\s*[\w.]*40[13]
      | HTTPException\(\s*[\w.]*40[13] | abort\(\s*40[13]\b
      | (?:raise|throw)\s+(?:new\s+)?[\w.]*(?:Forbidden|Unauthori[sz]ed|Permission\w*|AccessDenied)
    """,
    re.VERBOSE,
)


class RiskAnswer(BaseModel):
    """What the score says to one question, and what that rests on."""

    key: Literal["chance", "spread", "harm"]
    asks: str
    says: str  # a percentage, or yes or no
    why: str
    measured: bool


class Grade(BaseModel):
    score: int
    level: str
    # The level in one sentence.
    says: str
    answers: list[RiskAnswer] = []


ASKS = {
    "chance": "How likely does the edit change a result?",
    "spread": "How far would a mistake spread?",
    "harm": "Would the harm stay after the repair?",
}


def answer(key, says, why, measured=True):
    return RiskAnswer(key=key, asks=ASKS[key], says=says, why=why, measured=measured)


def spreads(files, cobol=False):
    """The percentage of planted mistakes that spread from code so many files rely on.

    COBOL has numbers of its own: its programs hand on files, and a mistake goes further
    with them than from one function to the next."""
    found = planted()
    if not found:
        return 0
    if cobol and found.cobol:
        found = found.cobol
    odds = found.start + found.slope * math.log1p(files)
    return round(100 / (1 + math.exp(-odds)))


def shares():
    """How often a result really changed, by who said what about edits that were run."""
    found = track()
    seen = {"model": [0, 0, 0, 0], "rules": [0, 0, 0, 0]}
    for s in (s for g in (found.groups if found else ()) for s in g.scores):
        # Right and wrong about edits that change something, then about the others.
        at = {"Sees that something changes": 0, "Sees that nothing changes": 2}
        if s.asks not in at:
            continue
        for who, right, all_of in (
            ("model", s.model, s.model_of),
            ("rules", s.rules or 0, s.rules_of or 0),
        ):
            seen[who][at[s.asks]] += right
            seen[who][at[s.asks] + 1] += all_of - right
    shown = {}
    for who, (hit, missed, calm, alarm) in seen.items():
        shown[who, True] = hit, hit + alarm
        shown[who, False] = missed, missed + calm
    return shown


def chance(who, says):
    """The percentage for one kind of answer, and the two numbers behind it.

    One edit of each kind is added, so that a few right answers never make it certain."""
    changed, all_of = shares()[who, says]
    return round(100 * (changed + 1) / (all_of + 2)), changed, all_of


class Chance(BaseModel):
    """How often edits changed a result after one kind of answer."""

    after: str
    changed: int
    edits: int
    percent: int


def chances():
    """What the Trust view says about the first question."""
    found = []
    for after, who, says in (
        ("The AI found a change, and its quotes held up", "model", True),
        ("The AI was not asked, and the code was changed", "rules", True),
        ("The AI expects no change", "model", False),
    ):
        percent, changed, all_of = chance(who, says)
        found.append(
            Chance(after=after, changed=changed, edits=all_of, percent=percent)
        )
    return found


def refuses(node, lines):
    """Whether some code decides who may do something, by its name or by what it does."""
    from .guards import ACCESS

    return bool(ACCESS.fullmatch(node.name) or REFUSES.search("\n".join(lines)))


def level(score):
    return LEVELS[(score >= MEDIUM) + (score >= HIGH)]


def grade(spread, harm, odds=100, known="", answers=()):
    """The score and the level. `known` says what is broken for certain."""
    if known:
        return Grade(score=100, level="High", says=known, answers=list(answers))
    score = round(odds * spread / 100)
    at = level(score)
    says = (
        f"Of 100 mistakes in code like this, about {score} spread to several places"
        if odds == 100
        else f"Of 100 edits like this, about {score} change something in several places"
    )
    # An edit that will hardly change anything leaves nothing wrong behind either.
    if harm and odds >= 50 and at != "High":
        at = LEVELS[LEVELS.index(at) + 1]
        says += (
            f". That harm stays after the repair, so it is {at} and not {level(score)}"
        )
    return Grade(score=score, level=at, says=says, answers=list(answers))
