"""How often the links and the suggested tests are right, as measured.

The numbers come from scripts/accuracy.py and scripts/regressions.py, which save them
beside this file. Nothing here is worked out while the app runs, and nothing is
copied by hand.
"""

import json
from functools import cache
from pathlib import Path

from pydantic import BaseModel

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
