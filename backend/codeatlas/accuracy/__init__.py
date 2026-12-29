"""How often the links and the suggested tests are right, as measured.

The numbers come from scripts/accuracy.py, scripts/regressions.py,
scripts/deletion_accuracy.py, scripts/edit_accuracy.py, scripts/repair_accuracy.py and
scripts/mistake_accuracy.py, which save them beside this file. Nothing here is worked out while the app runs. Only risk.json was written by
hand: it holds the results of the study in docs/RISK.md.
"""

import hashlib
import json
from functools import cache
from pathlib import Path

from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent


class Measured(BaseModel):
    language: str
    marked_by: str  # who says which links are right
    sample: str
    checked: int  # real links in the sample
    precision: float | None = None
    recall: float
    unseen: bool  # nobody improved the rules by reading these mistakes
    note: str = ""


class Way(BaseModel):
    name: str
    top_five: float
    tests: float
    share: float
    caught: float
    nothing_caught: int


class Choosing(BaseModel):
    pulls: int
    projects: list[str]
    ways: list[Way]


class Level(BaseModel):
    level: str
    before: float  # share of these functions that a later bug fix changed
    now: float


class Ranking(BaseModel):
    """0.5 is a coin toss, 1 is perfect."""

    before: float
    now: float
    without_history: float
    length_alone: float


class Study(BaseModel):
    """The risk score against bug fixes that came later."""

    measured_on: str
    projects: list[str]
    functions: int
    fixed: int
    fixes: int
    levels: list[Level]
    ranking: Ranking


class Trial(BaseModel):
    """How the risk did on the mistakes planted in one project."""

    project: str
    # Whether nothing was learned from this project.
    unseen: bool
    files: int
    mistakes: int
    spread: int  # how many of them broke something in more than one place
    # How well the order fits what broke: 0 is chance and 1 is perfect.
    before: float | None = None  # with the points that the score had until then
    now: float
    # By how many files rely on the code: how many mistakes, and what share spread.
    groups: list["Users"]


class Users(BaseModel):
    users: str
    mistakes: int
    spread: float
    said: float  # what the risk score says for them


class Batch(BaseModel):
    """Small mistakes planted in COBOL programs whose jobs were then run in order."""

    measured_on: str
    jobs: int
    programs: int
    start: float
    slope: float
    # `before` is how the numbers from Python did on it, without the files that one
    # program writes and another one reads.
    trial: Trial


class Planted(BaseModel):
    """Small mistakes planted in copies of projects whose tests were then run."""

    measured_on: str
    tests: int
    # The share that spreads is 1 / (1 + e^-(start + slope * ln(1 + files))).
    start: float
    slope: float
    trials: list[Trial]
    cobol: Batch | None = None


class Example(BaseModel):
    """One input that an edit makes a difference to, as it was seen."""

    entry: str
    input: str
    before: str
    after: str


class Known(BaseModel):
    """An edit that was run, and what was seen."""

    id: str
    title: str
    # The routes and jobs that were tried, and those where something differs.
    places: list[str]
    entries: list[str]
    changes: bool
    tried: int
    differing: int
    examples: list[Example]
    # In which words a right prediction can put it.
    when: str = ""
    before: str = ""
    after: str = ""


class Score(BaseModel):
    """How many of the answers to one question were right, of how many."""

    asks: str
    model: int
    model_of: int
    # Empty if the rules have no answer to this.
    rules: int | None = None
    rules_of: int | None = None


class Group(BaseModel):
    project: str
    # Whether no answer about it was read before the question to the model was final.
    unseen: bool
    # A real project of hundreds of files, not a small one written for this.
    large: bool = False
    files: int = 0
    edits: int
    # Each edit is asked about several times. 0 if no model was asked about them yet.
    answers: int
    # When the model was asked, and whether with the question that is sent today.
    asked_on: str = ""
    current: bool = False
    scores: list[Score]


class Kind(BaseModel):
    """The scores for one kind of edit, over all large projects."""

    # After it something no longer fits, or everything does and a result may change.
    kind: str
    edits: int
    scores: list[Score]


class Judged(BaseModel):
    """What came out for one edit."""

    title: str
    unseen: bool
    large: bool = False
    changes: bool
    # In how many of its answers the model was right in everything it said.
    asked: int
    model: int
    rules: bool


class Track(BaseModel):
    """How often a model and the rules were right about edits that were run."""

    measured_on: str
    model: str
    # What GitHub Copilot chose to answer with, if it said so.
    answered_by: str = ""
    groups: list[Group]
    kinds: list[Kind] = Field(default_factory=list)
    edits: list[Judged]


class Deleted(BaseModel):
    """Random deletions in one real project, and what really stopped working."""

    project: str
    files: int
    deletions: int
    # Deletions after which every file that cannot load was named, and no other.
    exact: int
    # The files that could not load, over all deletions, and how many were named.
    not_loading: int
    found: int
    false_alarms: int
    # Whether the project came with its tests, so that they could be run.
    tested: bool = True
    # Deletions that the project's own tests notice, and whether the test that is
    # suggested first is one that fails.
    noticed: int
    first_test: int
    first_three: int
    # Tests that it said will fail for certain, and those that did.
    sure: int = 0
    sure_right: int = 0


class Deletions(BaseModel):
    """What the static analysis says about code that is taken out, against running it."""

    measured_on: str
    projects: list[Deleted]


class Repaired(BaseModel):
    """What the model made of the broken drafts of one project."""

    project: str
    unseen: bool
    drafts: int
    # Each draft is sent several times.
    asked: int
    # Corrected code that passed the checks was offered.
    offered: int
    # The first repair was the expected code, or one of the two that can be offered.
    first: int
    any: int


class Broke(BaseModel):
    title: str
    unseen: bool
    asked: int
    first: int


class Repairs(BaseModel):
    """How often a model wrote the right code for drafts that went wrong."""

    measured_on: str
    model: str
    answered_by: str = ""
    groups: list[Repaired]
    drafts: list[Broke]


# language, file, part of the file, who marked it, what it is, unseen, note
MEASURES = (
    (
        "Python",
        "python",
        "held_out",
        "PyCG macro-benchmark (call graphs published with a research tool)",
        "{projects} real packages",
        True,
        "Links into and between a package's own functions. The rules were improved on"
        " 34 other packages of the benchmark, never on these.",
    ),
    (
        "TypeScript and JavaScript",
        "ts-unseen",
        "whole",
        "the TypeScript compiler, call by call",
        "{projects} real projects",
        True,
        "Calls whose target the compiler itself cannot name are left out.",
    ),
    (
        "JavaScript, tricky cases",
        "js",
        "small_programs",
        "SWARM-CG benchmark (research)",
        "{programs} tiny programs, one trick each",
        False,
        "",
    ),
    (
        "Solidity",
        "sol",
        "whole",
        "the Solidity compiler, call by call",
        "{projects} real projects",
        True,
        "Files the compiler cannot read, because a library is missing, are left out.",
    ),
    (
        "Java, tricky cases",
        "java",
        "small_programs",
        "CATS benchmark (research)",
        "{programs} tiny programs, one trick each",
        True,
        "Mostly calls made through reflection and other tricks that hide the target."
        " Its answers list only the calls each program is about, so precision cannot"
        " be told. Ordinary Java has not been measured.",
    ),
)
# Languages with no published answers to check against.
UNMEASURED = ("COBOL", "FORTRAN")


def saved(name):
    file = HERE / f"{name}.json"
    return json.loads(file.read_text()) if file.is_file() else None


@cache
def measured() -> list[Measured]:
    rows = []
    for language, name, part, marked_by, sample, unseen, note in MEASURES:
        said = (saved(name) or {}).get("summary", {}).get(part)
        if said:
            rows.append(
                Measured(
                    language=language,
                    marked_by=marked_by,
                    sample=sample.format(**said),
                    checked=said["right"] + said["missed"],
                    precision=said.get("precision"),
                    recall=said["recall"],
                    unseen=unseen,
                    note=note,
                )
            )
    return rows


@cache
def choosing() -> Choosing | None:
    said = saved("regressions")
    return Choosing(**said) if said else None


@cache
def study() -> Study | None:
    said = saved("risk")
    return Study(**said) if said else None


@cache
def planted() -> Planted | None:
    said = saved("planted")
    return Planted(**said) if said else None


@cache
def track() -> Track | None:
    said = saved("edits")
    return Track(**said["track"]) if said else None


@cache
def deletions() -> Deletions | None:
    said = saved("deletions")
    return Deletions(**said) if said else None


@cache
def repairs() -> Repairs | None:
    said = saved("repairs")
    return Repairs(**said) if said else None


def text_key(sources):
    """A name for the exact Python code of a project."""
    kept = hashlib.sha256()
    for path in sorted(p for p in sources if p.endswith(".py")):
        kept.update(f"{path}\0{sources[path]}\0".encode())
    return kept.hexdigest()


@cache
def runs():
    said = saved("edits")
    return {k: Known(**v) for k, v in said["known"].items()} if said else {}


def known(sources) -> Known | None:
    """What was seen when exactly this code was run, if it was."""
    return runs().get(text_key(sources))
