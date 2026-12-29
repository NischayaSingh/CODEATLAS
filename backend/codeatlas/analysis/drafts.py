"""What unsaved edits to several files could do to the rest of a project.

The project is read twice: as it was, and with every edit in place. The first graph
says who used code that is gone, the second who uses what is there now. Both are joined
into one, and the effect is followed from the edits outwards.

The percentages are estimates worked out by a fixed rule, not chances: nothing here was
compared with changes whose outcome is known. docs/AI_IMPACT.md explains the rule.
"""

import hashlib
import heapq
import re
import time
from collections import OrderedDict, defaultdict, deque
from difflib import SequenceMatcher
from threading import Lock
from typing import Literal

from pydantic import BaseModel, Field

from ..indexing.aside import WHY, uses
from ..indexing.coverage import gap
from ..indexing.engine import implicit, index
from ..indexing.store import workspace
from ..indexing.webtests import is_test
from ..models import Edge, Evidence, Graph, Node
from . import meaning
from .certain import IMPORTED, at_call, at_load, promised
from .guardian import structure
from .handed import handed
from .intel import (
    CALLABLE,
    STORES,
    Affected,
    Reading,
    Reason,
    beyond,
    count,
    harm_of,
    is_entry,
    lasting,
    mentions,
    network,
    some,
    spread_of,
)
from .meaning import Altered, Aspect
from .repairs import Repair, ending, unset, wanted, way_back
from .report import (
    Report,
    Step,
    Trail,
    breaking,
    build,
    markdown,
    relying,
    step,
    tested_by,
    verdict,
)
from .risk import HIGH, RiskAnswer, answer, chance, grade
from .selection import alike
from .syntax import Syntax, check, stopped
from .trust import Preferred, preferred

MOST_FILES = 40
LARGEST = 1_000_000
# What is left of an effect after each further step.
STEP = 0.7
# How much of an effect a kind of link passes on.
PASSES_ON = {
    "CALLS": 1.0,
    "CALLS_PROGRAM": 1.0,
    "RUNTIME_CALLS": 1.0,
    "PERFORMS": 1.0,
    "ROUTES_TO": 1.0,
    "EXECUTES": 1.0,
    "INSTANTIATES": 1.0,
    "GOTO": 1.0,
    "INHERITS": 0.9,
    "COPIES": 0.9,
    "USES": 0.9,
    "REFERS_TO": 0.9,
    "HTTP_CALLS": 0.8,
    "IMPORTS": 0.7,
    "READS": 0.6,
    "WRITES": 0.6,
}
# A file with such a link cannot load when the other one cannot be parsed.
LOADS = {"IMPORTS", "COPIES"}
# What a line starts with that defines something, in Python and in scripts.
DEFINES = r"\b(?:def|class|function|const|let|var|interface|type|enum)\s+%s\b"
# An address is its function, and making an object runs its constructor.
SAME_STEP = {"ROUTES_TO", "EXECUTES"}
SPREADS = {
    "CALLS": "is called by",
    "CALLS_PROGRAM": "is called by",
    "RUNTIME_CALLS": "was seen being called by",
    "PERFORMS": "is performed by",
    "ROUTES_TO": "answers",
    "EXECUTES": "runs when making",
    "INSTANTIATES": "is created by",
    "GOTO": "is reached from",
    "INHERITS": "is extended by",
    "COPIES": "is included by",
    "USES": "is used by",
    "REFERS_TO": "is relied on by",
    "HTTP_CALLS": "is requested by",
    "IMPORTS": "is imported by",
    "READS": "is read by",
    "WRITES": "writes to",
}
NOTHING = {"CONTAINS", "CO_CHANGES"}
CALLING = {"CALLS", "INSTANTIATES"}
# Loading a file or sharing a table is no step of a call.
NOT_ON_THE_WAY = NOTHING | {"IMPORTS", "READS", "WRITES"}
# How many files outside the map are named one by one.
MOST_UNOPENED = 6


class Draft(BaseModel):
    path: str
    text: str
    # SHA-256 of the text that the edit began from, to notice that it has changed.
    base: str = ""


class Watched(BaseModel):
    """A mismatch that an earlier answer named, to be looked at again."""

    kind: str = Field(max_length=20)
    caller: str = Field(max_length=2000)
    target: str = Field(max_length=2000)


class Drafts(BaseModel):
    repo: str
    files: list[Draft] = Field(max_length=MOST_FILES)
    # Which open page asks. A newer request of the same page replaces an older one.
    page: str = Field("", max_length=64)
    # Counts the edits of that page. The answer repeats it, to tell which text it is about.
    revision: int = Field(0, ge=0)
    watch: list[Watched] = Field(default_factory=list, max_length=200)


class Place(BaseModel):
    id: str
    name: str
    kind: str
    path: str = ""
    line: int = 0
    # Which text the line is in: draft, or original for code that is gone and for files
    # without an edit that could be read.
    version: str = "original"


class Proof(BaseModel):
    """A line of code that shows something, and the version it was read from."""

    version: str
    path: str
    line: int
    text: str = ""


class Hop(BaseModel):
    """One step of an effect, from the code nearer the edit to code that uses it."""

    source: Place
    target: Place
    spreads: str
    kind: str
    path: str = ""
    line: int = 0
    snippet: str = ""
    version: str = "original"
    confidence: float = 1
    resolution: str = "exact"
    # Why this link no longer works, when that is certain.
    broken: str = ""


class Factor(BaseModel):
    name: str
    percent: int
    why: str


class Touched(BaseModel):
    place: Place
    estimate: int


class FileImpact(BaseModel):
    path: str
    role: str  # code or test
    relation: str  # broken, direct, indirect or import
    edited: bool = False
    estimate: int
    confidence: int
    factors: list[Factor]
    why: str
    symbols: list[Touched]
    trace: list[Hop]


class Workflow(BaseModel):
    """An API, page, job or program that an effect reaches."""

    entry: Place
    label: str
    estimate: int
    broken: bool = False
    changed: bool = False
    # The file that cannot load, if that is why nothing of this starts.
    unloaded: str = ""
    trace: list[Hop]


class Break(BaseModel):
    """Code that no longer fits what it uses."""

    # The kind, who asks and for what, by their names in the original. A line that moves
    # leaves it the same.
    id: str
    kind: str  # call, gone, import, value, name or result
    caller: str
    target: str
    text: str
    path: str
    line: int
    by: str
    asks: str
    snippet: str = ""
    version: str = "original"
    sure: bool = True
    was: Proof | None = None  # what it uses, before the edits
    now: Proof | None = None  # and with them
    # From what it uses, through the code that asks, to where work enters.
    trace: list[Hop] = Field(default_factory=list)


class Resolved(BaseModel):
    """A mismatch that the edits would have, or had, and that was seen to be gone."""

    id: str
    kind: str
    caller: str
    target: str
    by: str
    asks: str
    text: str
    was: Proof | None = None  # the line that did not fit
    now: Proof | None = None  # the line that repaired it
    # What still deserves a look, though everything fits.
    still: str = ""
    trace: list[Hop] = Field(default_factory=list)


class Unsettled(BaseModel):
    """A mismatch of which nobody can say now whether it is gone."""

    id: str
    kind: str
    caller: str
    target: str
    by: str
    asks: str
    text: str
    path: str = ""
    line: int = 0


class RunFirst(BaseModel):
    """A test to run, and how the edits reach it."""

    place: Place
    trace: list[Hop]
    # Why it fails before it begins, if that is certain.
    fails: str = ""
    # Why it is worth a run although no link from it to the edit was found.
    guess: str = ""


class Fit(BaseModel):
    """A call as it is in the project, before any edit."""

    caller: Place
    target: Place
    call: Proof
    verdict: str  # fits, broken or unsure
    why: str = ""


class Baseline(BaseModel):
    path: str
    calls: list[Fit]
    count: int


class Unknown(BaseModel):
    # syntax, unread, call, unopened, outside, unresolved, mention or language
    kind: str
    text: str
    path: str = ""
    line: int = 0


class Risk(BaseModel):
    # How likely the edit changes a result, times how far a mistake there spreads.
    score: int
    level: str
    # The level in one sentence.
    says: str = ""
    answers: list[RiskAnswer] = Field(default_factory=list)
    # What is good to know beside it.
    notes: list[str] = Field(default_factory=list)
    # Set while an edited file cannot be read: why this is no final answer.
    provisional: str = ""


class Reach(BaseModel):
    percent: float
    files: int
    edited: int
    downstream: int
    tests: int  # how many of those downstream are tests
    total: int
    importers: int
    # How many of those downstream break for certain, whatever runs in them.
    certain: int = 0


class FileChange(BaseModel):
    path: str
    added: int
    removed: int
    quiet: bool
    problem: str = ""
    problem_line: int = 0
    problem_column: int = 0


class Claim(BaseModel):
    text: str
    places: list[Place] = Field(default_factory=list)


class Explanation(BaseModel):
    mode: str = "offline"
    model: str = ""
    claims: list[Claim]
    note: str = ""


class Stopped(BaseModel):
    """A file that cannot load: it needs one with a syntax error, or a name that is gone."""

    path: str
    # The file that it loads, and the line that does so.
    loads: str
    line: int
    text: str = ""
    # What is wrong with that line, to follow the name of the file.
    why: str = ""
    # The name that is gone, if the line asks for one.
    name: str = ""
    # 1 if it loads the edited file itself.
    steps: int
    role: Literal["code", "test"] = "code"
    # It loads the other only when it gets to that line, so not all of it is stopped.
    late: bool = False


class Picture(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


class LastReadable(BaseModel):
    """What was linked with the edited code when its file could still be read.

    It comes from the version before the syntax error. Nothing of it was checked against
    the draft, so it is kept apart from the findings.
    """

    files: list[FileImpact]
    tests: list[RunFirst]
    test_count: int


class Analysis(BaseModel):
    revision: int = 0
    complete: bool
    # How much of the edits the numbers below are about: whole, part or none. An edited
    # file that cannot be read is in none of them.
    measured: Literal["whole", "part", "none"] = "whole"
    # The edited files that could be read.
    covers: list[str] = Field(default_factory=list)
    syntax: Syntax = Field(default_factory=Syntax)
    last_readable: LastReadable | None = None
    # What cannot run as long as an edited file has a syntax error that is certain.
    stopped: list[Stopped] = Field(default_factory=list)
    # Files that still import something the edits took away, and those that need them.
    unloaded: list[Stopped] = Field(default_factory=list)
    # How fixed rules would repair that error.
    way_back: Repair | None = None
    edits: list[FileChange]
    changes: list[Altered]
    files: list[FileImpact]
    importers: list[FileImpact]
    workflows: list[Workflow]
    breaks: list[Break]
    resolved: list[Resolved]
    unsettled: list[Unsettled]
    tests: list[RunFirst]
    # How many tests the project has, whether they get to the edits or not.
    project_tests: int = 0
    unknowns: list[Unknown]
    reach: Reach
    risk: Risk
    explanation: Explanation
    report: Report
    picture: Picture
    # Whom to go by for this edit, before a model was asked.
    prefer: Preferred | None = None
    seconds: float = 0


class Refused(ValueError):
    """Drafts that cannot be used, with a reason for the reader."""


class Outdated(Refused):
    """Drafts of a file that has another text by now."""


def place(node):
    return Place(
        id=node.id,
        name=node.name,
        kind=node.kind,
        path=node.path,
        line=node.start_line,
    )


def percent(share):
    return max(1, min(100, round(100 * share)))


def name_of(kind, caller, target):
    """What a mismatch is known by, however its lines move."""
    return f"{kind}|{caller}|{target}"


def file_of(key):
    """The file in the id of some code, which may be in neither version any more."""
    return key.split(":", 2)[-1].rpartition("#")[0]


def last_name(j, key):
    for g in (j.old, j.new):
        if key in g.nodes:
            return g.nodes[key].name
    return key.rpartition("#")[2].rpartition(".")[2]


# Reading both versions -------------------------------------------------------

remembering = Lock()
# A whole project takes much memory, so only the last one is kept.
originals, analyses = OrderedDict(), OrderedDict()


def recall(kept, key, make, most):
    with remembering:
        if key in kept:
            kept.move_to_end(key)
            return kept[key]
    made = make()
    with remembering:
        kept[key] = made
        while len(kept) > most:
            kept.popitem(last=False)
    return made


def fingerprint(g):
    kept = hashlib.sha256(f"{workspace.get()}\0{g.id}\0{g.version}".encode())
    for path, text in g.sources.items():
        kept.update(f"\0{path}\0{text}".encode())
    return kept.hexdigest()


def before(g, key):
    """The project as it was, read the same way as the version with the edits in it.

    A project on this computer was read from a folder of the same name, so its stored
    graph will do. A hosted one came from a ZIP whose folder may have had another.
    """
    if not workspace.get():
        return g
    return recall(originals, key, lambda: index(None, given=g), 1)


def accepted(g, files):
    """The edits that differ from the project, checked and by path."""
    if len({f.path for f in files}) != len(files):
        raise Refused("A file is in this change twice")
    found = {}
    for f in files:
        if f.path not in g.sources:
            raise Refused(
                f"{f.path} is not one of the files CodeAtlas read in this project, so "
                "it cannot say what a change to it does"
            )
        try:
            size = len(f.text.encode())
        except UnicodeEncodeError as exc:
            raise Refused(f"{f.path} has a character that is not text") from exc
        if size > LARGEST:
            raise Refused(f"{f.path} is larger than 1 MB")
        was = hashlib.sha256(g.sources[f.path].encode()).hexdigest()
        if f.base and f.base != was:
            raise Outdated(
                f"{f.path} was changed in the project after you began to edit it. "
                "Reset your draft of it, or copy it and start again from the new text"
            )
        text = f.text.replace("\r\n", "\n").replace("\r", "\n")
        text = text.removeprefix("\N{ZERO WIDTH NO-BREAK SPACE}")
        if text != g.sources[f.path]:
            found[f.path] = text
    return found


def takes(g, key):
    """What calling some code hands over, for a class through its constructor."""
    node = g.nodes.get(key)
    if node and node.kind == "class":
        made = [
            n
            for n in meaning.children(g, node)
            if n.name in ("__init__", "constructor", node.name)
        ]
        node = made[0] if len(made) == 1 else None
    if not node or node.kind not in ("function", "method"):
        return None, None
    said = meaning.shape(g, node)
    return node, said and said.params


def proof(g, path, line, version="original"):
    rows = g.sources.get(path, "").splitlines()
    text = rows[line - 1].strip()[:350] if 0 < line <= len(rows) else ""
    return Proof(version=version, path=path, line=line, text=text)


# Joining them ----------------------------------------------------------------


class Joined:
    """Both versions as one graph, with what the edits did to it."""

    def __init__(self, old, texts):
        self.old, self.texts = old, texts
        self.unknowns, self.edits = [], []
        self.syntax = check(old, texts)
        self.unread = {d.path: d for d in self.syntax.errors}
        for d in self.syntax.errors:
            self.unknowns.append(
                Unknown(
                    kind="syntax",
                    text=f"{d.path} cannot be read: {d.text}. "
                    + (
                        "What its edit does once that is repaired is not known yet"
                        if d.certain
                        else "What this edit changes, reaches or breaks is not known"
                    ),
                    path=d.path,
                    line=d.line,
                )
            )
        self.readable = [p for p in texts if p not in self.unread]
        # Left out, a file that cannot be read would look deleted. So it stays as it
        # was, and nothing that passes through it counts as found.
        sources = {**old.sources, **{p: texts[p] for p in self.readable}}
        given = old.model_copy(update={"sources": sources})
        self.new = (
            index(None, given=given, passing=set(self.readable))
            if self.readable
            else old
        )
        self.changes, self.names = [], {}
        # Code that an edit touches in a file that cannot be read.
        self.guessed = set()
        # That whose defining line is gone, so nothing would find it.
        self.lost = []
        self.moved = {}
        self.values = {}
        self.links = []
        self.ghosts = {}
        self.replaced = set()
        self.breaks = {}
        # Mismatches with a file that cannot be read now, so nobody can tell.
        self.unsure = []
        self.leads = {}
        self.find_changes()
        for path in self.unread:
            self.guess(path)
        self.find_data()
        touched = {c.path for c in self.changes}
        for path in self.readable:
            if path in touched and not meaning.checked(path):
                self.unknowns.append(
                    Unknown(
                        kind="syntax",
                        text=f"Syntax is not checked in this language, so read {path} "
                        "through yourself",
                        path=path,
                        line=1,
                    )
                )
        self.altered = {c.id: c for c in self.changes}
        self.back = {new: old for old, new in self.moved.items()}
        self.find_left_behind()
        self.find_misfits()
        self.find_empty()
        self.find_unset()
        self.join()

    @property
    def known(self):
        """The changes that were read, not those that a syntax error hides."""
        return [c for c in self.changes if c.id not in self.guessed]

    # Which text a line is from.

    def version(self, path):
        return "draft" if path in self.readable else "original"

    def place(self, node):
        value = self.values.get(node.id)
        gone = value[1] == "removed" if value else node.id not in self.new.nodes
        found = place(node)
        found.version = "original" if gone else self.version(node.path)
        return found

    def proof(self, g, path, line):
        return proof(g, path, line, self.version(path) if g is self.new else "original")

    def before_id(self, key):
        """The name of some code in the original, if it was there."""
        return self.back.get(key, key)

    # What changed.

    def find_changes(self):
        gone, come, both = [], [], []
        for path in self.readable:
            a, b = meaning.symbols(self.old, path), meaning.symbols(self.new, path)
            gone += [a[i] for i in sorted(a.keys() - b.keys())]
            come += [b[i] for i in sorted(b.keys() - a.keys())]
            both += [(a[i], b[i]) for i in sorted(a.keys() & b.keys())]
        coded = {"module", "constant"}
        self.moved = meaning.pairs(
            self.old,
            self.new,
            [n for n in gone if n.kind not in coded],
            [n for n in come if n.kind not in coded],
        )
        for i, j in self.moved.items():
            a, b = self.old.nodes[i], self.new.nodes[j]
            if a.name != b.name:
                self.names[a.name] = b.name
        for i, j in sorted(self.moved.items()):
            a, b = self.old.nodes[i], self.new.nodes[j]
            if a.parent_id in self.moved:
                status = "changed"  # it went along with its class
            else:
                status = "moved" if a.name == b.name else "renamed"
            aspects = meaning.compare(self.old, self.new, a, b, self.names)
            if aspects or status != "changed":
                self.note(b, status, aspects, a)
        for a, b in both:
            if b.kind in ("module", "constant"):
                continue
            aspects = meaning.compare(self.old, self.new, a, b, self.names)
            if aspects:
                self.note(b, "changed", aspects)
        for n in gone:
            if n.id not in self.moved and n.kind not in coded:
                self.note(n, "removed", [])
        for n in come:
            if n.id not in self.back_ids() and n.kind not in coded:
                self.note(n, "added", [])
        for path in self.readable:
            self.find_values(path)
            self.find_addresses(path)

    def back_ids(self):
        return set(self.moved.values())

    def note(self, node, status, aspects, was=None):
        if node.parent_id and status in ("added", "removed"):
            # Said once, for the class rather than for each of its methods.
            above = {c.id for c in self.changes if c.status == status}
            if node.parent_id in above:
                return
        self.changes.append(
            Altered(
                id=node.id,
                name=node.name,
                kind=node.kind,
                path=node.path,
                line=node.start_line,
                version="original" if status == "removed" else self.version(node.path),
                status=status,
                was=was.id if was else "",
                was_name=was.name if was and was.name != node.name else "",
                aspects=aspects,
            )
        )

    def find_values(self, path):
        """Constants, settings and other lines outside any function."""
        same = meaning.renaming(self.names)
        tops = [
            meaning.top_level(path, g.sources[path], g) for g in (self.old, self.new)
        ]
        home = self.home(path)
        for name in sorted(tops[0][0].keys() | tops[1][0].keys()):
            a, b = (t[0].get(name, ("", 0)) for t in tops)
            if same(a[0]) == b[0]:
                continue
            g, line = (self.new, b[1]) if b[1] else (self.old, a[1])
            rows = [
                g.sources[path].splitlines()[at - 1].strip()[:200] if at else ""
                for g, at in ((self.old, a[1]), (self.new, b[1]))
            ]
            status = "changed" if a[1] and b[1] else "added" if b[1] else "removed"
            node = self.value(path, name, line)
            text = f"Its value changed from {rows[0]} to {rows[1]}"
            if status == "changed" and rows[0] == rows[1]:
                # The difference is further down in a value of several lines.
                text, rows, line = self.inside(path, a[1], b[1])
            aspects = [
                Aspect(
                    kind="value", text=text, before=rows[0], after=rows[1], line=line
                )
            ]
            self.values[node.id] = node, status
            self.note(node, status, aspects if status == "changed" else [])
        rest = [[(n, same(w)) for n, w in tops[0][1]], tops[1][1]]
        if sorted(w for _, w in rest[0]) != sorted(w for _, w in rest[1]):
            kept = {w for _, w in rest[0]}
            line = next((n for n, w in rest[1] if w not in kept), 1)
            shown = self.new.sources[path].splitlines()
            self.note(
                home.model_copy(update={"start_line": line}),
                "changed",
                [
                    Aspect(
                        kind="statement",
                        text="Code that runs when the file is loaded changed",
                        after=shown[line - 1].strip()[:200] if shown else "",
                        line=line,
                    )
                ],
            )

    def home(self, path):
        """The module, or whatever else stands for all of a file."""
        nodes = self.new.nodes.values()
        return next(n for n in nodes if n.path == path and n.kind != "file")

    def value(self, path, name, line):
        """A value outside of any function, as something that code can be linked to."""
        home = self.home(path)
        return Node(
            id=f"value:{home.lang}:{path}#{name}",
            kind="value",
            name=name,
            qualname=f"{home.qualname}.{name}",
            lang=home.lang,
            path=path,
            start_line=line,
            end_line=line,
            parent_id=home.id,
            domain_id=home.domain_id,
            layer=home.layer,
        )

    def inside(self, path, first, second):
        """What differs in a value whose first line is the same in both versions."""
        old = self.old.sources[path].splitlines()[first - 1 :]
        new = self.new.sources[path].splitlines()[second - 1 :]
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new, False).get_opcodes():
            if tag == "equal":
                continue
            gone, come = (
                " ".join(r.strip() for r in rows)[:200].rstrip(",")
                for rows in (old[i1:i2], new[j1:j2])
            )
            said = f"{gone} became {come}" if gone and come else ""
            said = said or (f"{gone} was taken out" if gone else f"{come} was put in")
            return f"In its value, {said}", [gone, come], second + j1
        return "Its value changed", ["", ""], second

    def find_addresses(self, path):
        """APIs that came, went or have another address."""
        found = []
        for g in (self.old, self.new):
            leads = {e.src: e.dst for e in g.edges if e.kind == "ROUTES_TO"}
            found.append(
                {
                    n.id: (n, leads.get(n.id, ""))
                    for n in g.nodes.values()
                    if n.path == path and n.kind == "endpoint"
                }
            )
        gone = [v for k, v in found[0].items() if k not in found[1]]
        come = [v for k, v in found[1].items() if k not in found[0]]
        for a, to in gone:
            to = self.moved.get(to, to)
            match = next((c for c in come if to and c[1] == to), None)
            if match:
                come.remove(match)
                b = match[0]
                self.moved[a.id] = b.id
                said = f"Its address changed from {a.name} to {b.name}"
                aspects = [Aspect(kind="api", text=said, line=b.start_line)]
                aspects[0].before, aspects[0].after = a.name, b.name
                self.note(b, "renamed", aspects, a)
                # The address is written in the decorator, so that is the same edit.
                for c in [c for c in self.changes if c.id == match[1]]:
                    c.aspects = [x for x in c.aspects if x.kind != "wrappers"]
                    if not c.aspects and c.status == "changed":
                        self.changes.remove(c)
            else:
                self.note(a, "removed", [])
        for b, _ in come:
            self.note(b, "added", [])

    def guess(self, path):
        """The code an edit touches in a file that can no longer be read."""
        a, b = self.old.sources[path].splitlines(), self.texts[path].splitlines()
        rows, taken = set(), set()
        for tag, i1, i2, _, _ in SequenceMatcher(None, a, b, False).get_opcodes():
            if tag != "equal":
                rows |= set(range(i1 + 1, max(i2, i1 + 1) + 1))
                taken |= set(range(i1 + 1, i2 + 1))
        inner = {}
        nodes = meaning.symbols(self.old, path).values()
        for row in rows:
            held = [n for n in nodes if n.start_line <= row <= n.end_line]
            if held:
                nearest = min(held, key=lambda n: n.end_line - n.start_line)
                inner.setdefault(nearest.id, (nearest, row))
        error = self.unread[path]
        said = f"Its edit cannot be read: {error.said}"
        for node, _ in inner.values():
            gone = self.undefined(node, a, b, taken)
            if node.kind == "constant":
                # Who uses a value is looked up for values, not for constants.
                node = self.value(path, node.name, node.start_line)
                self.values[node.id] = node, "changed"
            self.guessed.add(node.id)
            aspects = [Aspect(kind="unread", text=said, line=error.line)]
            if gone:
                self.lost.append(node)
                aspects.insert(0, Aspect(kind="unread", text=gone, line=error.line))
            self.note(node, "changed", aspects)

    def undefined(self, node, before, after, taken):
        """What to say if the line is gone that gives some code its name.

        That shows in the text alone, so it is known without parsing the draft.
        """
        if not node.path.endswith((".py", *meaning.SCRIPTS)):
            return ""
        defines = re.compile(DEFINES % re.escape(node.name))
        if not any(defines.search(r) for r in before[node.start_line - 1 :][:3]):
            return ""
        if any(defines.search(r) for r in after):
            return ""
        rows = range(node.start_line, node.end_line + 1)
        with_it = len(taken.intersection(rows)) - 1
        said = "The line that defines it was taken out"
        if with_it > 0:
            said += f", with {with_it} of its other {len(rows) - 1} lines"
        return said

    def find_data(self):
        """Tables and files that a function came to use, or stopped using."""
        kept = [defaultdict(set), defaultdict(set)]
        lines = [{}, {}]
        for i, g in enumerate((self.old, self.new)):
            for e in g.edges:
                if e.kind in ("READS", "WRITES") and g.nodes[e.dst].kind in STORES:
                    src = self.moved.get(e.src, e.src) if not i else e.src
                    kept[i][src].add((e.kind, e.dst))
                    lines[i][src, e.kind, e.dst] = e.evidence[0]
        named = {c.id: c for c in self.changes}
        for src in sorted(kept[0].keys() | kept[1].keys()):
            node = self.new.nodes.get(src)
            if not node or node.path not in self.readable:
                continue
            for i, word in ((1, "Now"), (0, "No longer")):
                for kind, dst in sorted(kept[i][src] - kept[1 - i][src]):
                    store = (self.new if i else self.old).nodes[dst].name
                    verb = {"READS": "read", "WRITES": "write"}[kind]
                    verb += "s"
                    seen = lines[i][src, kind, dst]
                    said = Aspect(
                        kind="data",
                        text=f"{word} {verb} {store}",
                        line=seen.line if i else node.start_line,
                    )
                    said.after, said.before = (
                        (seen.snippet, "") if i else ("", seen.snippet)
                    )
                    if src in named and named[src].status != "added":
                        named[src].aspects.append(said)
                    elif src not in named:
                        self.note(node, "changed", [said])
                        named[src] = self.changes[-1]

    # What no longer fits together.

    def place_now(self, key):
        """Code of the old version as it is now, or None when it is gone."""
        return self.new.nodes.get(self.moved.get(key, key))

    def shown(self, path, line):
        rows = self.new.sources.get(path, "").splitlines()
        return rows[line - 1].strip()[:350] if 0 < line <= len(rows) else ""

    def find_left_behind(self):
        """Code that still asks for something the edits took away."""
        now, lines, had = defaultdict(set), defaultdict(set), defaultdict(dict)
        for e in self.new.edges:
            # That a program holds a paragraph of the new name does not say that it
            # asks for it by that name.
            if e.kind in NOTHING:
                continue
            now[e.src].add(e.dst)
            lines[e.src, e.dst] |= {ev.line for ev in e.evidence}
        for e in self.old.edges:
            users, to = had[self.moved.get(e.src, e.src)], self.moved.get(e.dst, e.dst)
            users[to] = users.get(to, set()) | {ev.line for ev in e.evidence}
        gone = {
            i
            for i, n in self.old.nodes.items()
            if i not in self.new.nodes
            and n.path in self.readable
            and n.kind not in ("file", "constant")
        }
        for e in self.old.edges:
            if e.kind in NOTHING:
                continue
            src, target = self.place_now(e.src), self.old.nodes[e.dst]
            if not src or not target.path or src.id in gone:
                continue
            lost = e.dst in gone
            if not lost and (
                src.path not in self.readable or e.dst in now[src.id] or not target.path
            ):
                continue
            if target.kind in ("module", "file") or e.dst == e.src:
                continue
            if not lost and e.kind == "IMPORTS":
                continue  # no longer importing it is only wrong if it is still used
            if self.moved.get(e.dst) in now[src.id]:
                continue  # it already uses the new name or place
            line = self.still(src, target, e)
            if not line:
                continue
            others = [self.new.nodes[i] for i in now[src.id] if i in self.new.nodes]
            if any(
                n.name == target.name
                and n.path
                and n.kind not in ("value", "module", "file")
                and n.id != src.id
                # Code can use two things of one name, such as refresh() and a method
                # feed.refresh(). That it still uses the other says nothing about this.
                and (line in lines[src.id, n.id] or n.id not in had[src.id])
                # Nor does one line that names both, as in a.density(x) == b.density(y).
                and not (
                    had[src.id].get(n.id, set()) & {ev.line for ev in e.evidence}
                    and self.times(src.path, line, target.name) > 1
                )
                for n in others
            ):
                # Something else has that name now, and is what it reaches.
                if lost and src.id not in self.altered:
                    self.replace_link(src, target, e, line)
                continue
            if not lost and not self.dropped(src, target):
                continue
            called = self.moved.get(e.dst)
            verb = "imports" if e.kind == "IMPORTS" else "uses"
            if e.kind in CALLING:
                verb = "calls"
            elif e.kind == "HTTP_CALLS":
                verb = "asks for"
            why = "which is no longer imported there"
            if lost:
                why = "which was removed"
                if called:
                    b = self.new.nodes[called]
                    why = (
                        f"which is now called {b.name}"
                        if b.name != target.name
                        else f"which has moved to {b.path}"
                    )
            kind = "gone" if lost else "import"
            said = f"It still {verb} {target.name}, {why}"
            self.break_link(kind, src, target, e, line, said)

    def times(self, path, line, name):
        """How often a line of the edited project has a name."""
        rows = self.new.sources[path].splitlines()
        row = rows[line - 1] if 0 < line <= len(rows) else ""
        return len(re.findall(rf"(?<![\w$]){re.escape(name)}(?![\w$])", row))

    def still(self, src, target, e):
        """The line on which some code asks for a name, or 0."""
        text = self.new.sources.get(src.path, "")
        if e.kind == "HTTP_CALLS" or target.kind == "endpoint":
            fixed = max(
                re.split(r"\{[^}]*\}|<[^>]*>", target.name.split(" ")[-1]), key=len
            )
            rows = text.splitlines()[src.start_line - 1 : src.end_line]
            at = next((i for i, r in enumerate(rows) if fixed in r), -1)
            return src.start_line + at if at >= 0 and len(fixed) > 1 else 0
        whole = src.kind == "module"
        first, last = (1, 10**9) if whole else (src.start_line, src.end_line)
        said = e.evidence[0].snippet
        for n, row in enumerate(text.splitlines(), 1):
            # The line that said so before, if it is still there.
            if first <= n <= last and said and row.strip()[:350] == said:
                if meaning.uses(src.path, text, target.name, n, n):
                    return n
        line = meaning.uses(src.path, text, target.name, first, last)
        if line or src.id in self.altered or src.path in self.texts and whole:
            return line
        # The same words as before under a name of its own: import total as t.
        earlier = self.old.nodes.get(e.src)
        return src.start_line + e.evidence[0].line - earlier.start_line

    def dropped(self, src, target):
        """Whether the file of some code no longer imports what it uses."""
        home = meaning.top_level(src.path, self.new.sources[src.path], self.new)[2]
        was = meaning.top_level(src.path, self.old.sources[src.path], self.old)[2]
        names = {target.name, target.path.rpartition("/")[2].partition(".")[0]}

        def told(rows):
            return any(
                re.search(rf"\b{re.escape(n)}\b", r) for _, r in rows for n in names
            )

        return target.path != src.path and told(was) and not told(home)

    def replace_link(self, src, target, e, line):
        """Another version of what was removed, such as the inherited one, runs now."""
        self.replaced.add(target.id)
        self.haunt(target)
        self.links.append(
            self.link(src, target.id, e.kind, line, e.confidence, e.resolution)
        )

    def haunt(self, target):
        """Keeps removed code in the graph, for what still leads to it."""
        if target.id not in self.new.nodes:
            # No line of its own any more, so nothing reads the wrong code for it.
            self.ghosts[target.id] = target.model_copy(
                update={"start_line": 0, "end_line": 0}
            )

    def note_break(self, kind, src, target, line, text, sure):
        """Records that some code no longer fits what it uses, if both can be read."""
        caller, asked = self.before_id(src.id), self.before_id(target.id)
        if self.unread.keys() & {src.path, target.path}:
            self.unsure.append((kind, caller, asked))
            return False
        was, now = self.definitions(target.id)
        self.breaks[src.id, target.id] = Break(
            id=name_of(kind, caller, asked),
            kind=kind,
            caller=caller,
            target=asked,
            text=text,
            path=src.path,
            line=line,
            by=src.name,
            asks=target.name,
            snippet=self.shown(src.path, line),
            version=self.version(src.path),
            sure=sure,
            was=was,
            now=now,
        )
        return True

    def definitions(self, key):
        """Where some code is defined, before the edits and with them."""
        if key.startswith("value:"):
            path, name, found = file_of(key), key.rpartition("#")[2], []
            for g in (self.old, self.new):
                top = meaning.top_level(path, g.sources.get(path, ""), g)[0]
                line = top.get(name, ("", 0))[1]
                found.append(self.proof(g, path, line) if line else None)
            return tuple(found)
        was = self.old.nodes.get(self.before_id(key))
        now = self.new.nodes.get(self.moved.get(key, key))
        return tuple(
            self.proof(g, n.path, n.start_line) if n and n.path else None
            for g, n in ((self.old, was), (self.new, now))
        )

    def break_link(self, kind, src, target, e, line, text):
        if (src.id, target.id) in self.breaks:
            return
        if not self.note_break(kind, src, target, line, text, e.confidence > 0.7):
            return
        self.haunt(target)
        self.links.append(
            self.link(src, target.id, e.kind, line, e.confidence, e.resolution)
        )

    def link(self, src, dst, kind, line, confidence, resolution="exact"):
        return Edge(
            id=f"draft:{src.id}>{dst}:{kind}",
            src=src.id,
            dst=dst,
            kind=kind,
            confidence=confidence,
            resolution=resolution,
            evidence=[
                Evidence(path=src.path, line=line, snippet=self.shown(src.path, line))
            ],
        )

    def find_misfits(self):
        """Calls that no longer hand over what a function takes."""
        asks = {
            c.id
            for c in self.changes
            if any(a.kind in ("signature", "optional") for a in c.aspects)
        }
        asks |= {self.new.nodes[i].parent_id for i in asks if i in self.new.nodes}
        earlier = defaultdict(list)
        for e in self.old.edges:
            if e.kind in CALLING:
                src, dst = (self.moved.get(i, i) for i in (e.src, e.dst))
                earlier[src, dst].append(e)
        for e in self.new.edges:
            if e.kind not in CALLING:
                continue
            src, dst = self.new.nodes[e.src], self.new.nodes[e.dst]
            if dst.id not in asks and src.id not in self.altered or not dst.path:
                continue
            node, now = takes(self.new, dst.id)
            if now is None:
                continue
            calls = [
                (ev.line, call)
                for ev in e.evidence
                for call in meaning.calls_at(
                    ev.path, self.new.sources[ev.path], ev.line, dst.name
                )
            ]
            wrong = [
                (line, said)
                for line, call in calls
                if (said := meaning.misfit(now, call))
            ]
            if not wrong and dst.id not in asks:
                continue
            was_id = self.back.get(dst.id, dst.id)
            _, was = takes(self.old, was_id)
            before = (
                [
                    call
                    for old in earlier[src.id, dst.id]
                    for ev in old.evidence
                    for call in meaning.calls_at(
                        ev.path,
                        self.old.sources[ev.path],
                        ev.line,
                        self.old.nodes[was_id].name,
                    )
                ]
                if was is not None
                else []
            )
            if not wrong:
                # The number of values still fits, but they may land elsewhere. Only
                # calls that pair up one to one can be compared.
                if len(before) == len(calls):
                    for (line, call), old in zip(calls, before, strict=True):
                        if said := meaning.shifted(was, now, old, call):
                            self.break_link("call", src, dst, e, line, said)
                            break
                self.doubt(src, dst, e, calls)
                continue
            # A decorator may hand over values too. If the calls did not fit before
            # either, nothing can be told from counting.
            fitted = [meaning.misfit(was, call) == "" for call in before]
            line, said = wrong[0]
            if all(fitted) and (fitted or not meaning.shape(self.new, node).wrappers):
                said = f"Its call to {dst.name} no longer fits: {said}"
                self.break_link("call", src, dst, e, line, said)
            else:
                self.unknowns.append(
                    Unknown(
                        kind="call",
                        text=f"{src.name} may not call {dst.name} the way it asks: {said}",
                        path=src.path,
                        line=line,
                    )
                )

    def empty(self, node):
        """Whether a Python function gave a result before the edits, and no longer does."""
        was = self.old.nodes.get(self.before_id(node.id))
        return bool(
            was
            and node.kind in CALLABLE
            and was.path.endswith(".py")
            and ending(self.old.sources[was.path], was) == "result"
            and ending(self.new.sources[node.path], node) == "nothing"
        )

    def takes_result(self, src, dst):
        """The first line that does something with the result of a Python function."""
        for e in self.leaving(self.new, src.id):
            if e.dst != dst.id or e.kind != "CALLS" or not src.path.endswith(".py"):
                continue
            for ev in e.evidence:
                if wanted(self.new.sources[ev.path], ev.line, dst.name):
                    return e, ev.line
        return None, 0

    def find_empty(self):
        """Calls that go on with a result that is not returned any more."""
        for c in self.known:
            dst = self.new.nodes.get(c.id)
            if not dst or dst.path not in self.readable or not self.empty(dst):
                continue
            for key in {e.src for e in self.new.edges if e.dst == dst.id}:
                src = self.new.nodes[key]
                if (src.id, dst.id) in self.breaks or src.id == dst.id:
                    continue
                e, line = self.takes_result(src, dst)
                if e:
                    said = f"It uses what {dst.name} returns, and that is nothing now"
                    self.break_link("result", src, dst, e, line, said)

    def doubt(self, src, dst, e, calls):
        """Says so when a call to something with new rules could not be checked."""
        if (src.id, dst.id) in self.breaks or not any(
            a.kind == "signature"
            for i in (dst.id, *(c.id for c in meaning.children(self.new, dst)))
            if i in self.altered
            for a in self.altered[i].aspects
        ):
            return
        at = e.evidence[0]
        if not calls:
            text = (
                f"{src.name} uses {dst.name}, which now takes other values, but what "
                "it hands over could not be read"
            )
        elif any(call.open for _, call in calls):
            text = (
                f"{src.name} hands {dst.name} a list, and the source does not say how "
                "many values are in it, so whether it still fits is not known"
            )
        else:
            return
        self.unknowns.append(
            Unknown(kind="call", text=text, path=at.path, line=at.line)
        )

    # What the edits repaired.

    def leaving(self, g, key):
        """The links that some code has to other code."""
        which = g is self.new
        if which not in self.leads:
            self.leads[which] = defaultdict(list)
            for e in g.edges:
                if e.kind not in NOTHING:
                    self.leads[which][e.src].append(e)
        return self.leads[which][key]

    def calls(self, g, src, dst):
        """The calls that some code makes to another, as [(line, call)]."""
        return [
            (ev.line, call)
            for e in self.leaving(g, src.id)
            if e.dst == dst.id and e.kind in CALLING
            for ev in e.evidence
            for call in meaning.calls_at(ev.path, g.sources[ev.path], ev.line, dst.name)
        ]

    def would_break(self):
        """What the edits would have broken, had the other files stayed as they were.

        Worked out from the two versions alone, so it does not matter in which order
        they were edited, or whether the page was loaded again in between.
        """
        found = []
        for e in self.old.edges:
            if e.kind in NOTHING:
                continue
            src, dst = self.old.nodes[e.src], self.old.nodes[e.dst]
            if src.path not in self.readable or dst.path not in self.readable:
                continue
            if src.path == dst.path or dst.kind in ("module", "file"):
                continue
            now = self.place_now(e.dst)
            if not now or now.id != e.dst:
                if e.kind != "IMPORTS" and dst.kind != "constant":
                    found.append(("gone", e.src, e.dst))
                continue
            change = self.altered.get(now.id)
            if e.kind not in CALLING or not change:
                continue
            _, was = takes(self.old, e.dst)
            _, asks = takes(self.new, now.id)
            for _, call in self.calls(self.old, src, dst):
                if meaning.misfit(was, call) == "" and (
                    meaning.misfit(asks, call) or meaning.shifted(was, asks, call, call)
                ):
                    found.append(("call", e.src, e.dst))
                    break
        return found

    def settle(self, watched=()):
        """Which mismatches are gone for certain, and which cannot be told now."""
        open_ = {(b.caller, b.target) for b in self.breaks.values()}
        resolved, unsettled = {}, {}
        asked = [*self.would_break(), *watched, *self.unsure]
        for kind, caller, target in dict.fromkeys(asked):
            if (caller, target) in open_:
                continue
            common = dict(
                id=name_of(kind, caller, target),
                kind=kind,
                caller=caller,
                target=target,
                by=last_name(self, caller),
                asks=last_name(self, target),
            )
            sure, found = self.judge(kind, caller, target)
            # One answer for each pair: a call that follows a rename is one repair.
            if sure:
                resolved[caller, target] = Resolved(**common, **found)
            else:
                unsettled[caller, target] = Unsettled(**common, **found)
        return list(resolved.values()), list(unsettled.values())

    def judge(self, kind, caller, target):
        """Whether one mismatch is gone, as (certain, what to say)."""
        for path in (file_of(caller), file_of(target)):
            if error := self.unread.get(path):
                said = f"{path} cannot be read now ({error.said}), "
                said += "so this could not be checked again"
                return False, dict(text=said, path=path, line=error.line)
        src, dst = self.place_now(caller), self.place_now(target)
        name = last_name(self, target)
        was = self.earlier(caller, target)
        if not src:
            return True, dict(text="The code that asked for it was removed", was=was)
        if kind == "name":
            path = file_of(target)
            if name in dict(self.unset(path)):
                return False, dict(text=f"Nothing sets {name}", path=path, line=0)
            return True, dict(text=f"{name} is set again, or nothing reads it")
        if kind == "result" and dst:
            _, line = self.takes_result(src, dst)
            if line and self.empty(dst):
                said = f"{name} still returns nothing"
                return False, dict(text=said, path=src.path, line=line)
            said = (
                f"{name} returns a result again" if line else "It needs no result now"
            )
            now = self.proof(self.new, dst.path, dst.start_line)
            return True, dict(text=said, was=was, now=now)
        first, last = src.start_line, src.end_line
        if src.kind == "module":
            first, last = 1, 10**9
        text = self.new.sources[src.path]
        said_at = meaning.uses(src.path, text, name, first, last)
        reached = {e.dst: e for e in self.leaving(self.new, src.id)}
        if kind == "call" and dst:
            return self.judge_call(src, dst, was, said_at)
        if dst and dst.id in reached:
            at = reached[dst.id].evidence[0]
            where = (
                f"uses {dst.name}" if dst.name != name else f"finds it in {dst.path}"
            )
            if dst.id == target:
                where = f"reaches {name} again"
            now = self.proof(self.new, at.path, at.line)
            return True, dict(text=f"It now {where}", was=was, now=now)
        if not said_at:
            return True, dict(text=f"It no longer uses {name}", was=was)
        if kind == "value" and (at := self.definitions(target)[1]):
            return True, dict(text=f"{name} is there again", was=was, now=at)
        for key, e in reached.items():
            other = self.new.nodes[key]
            if other.name == name and other.path:
                now = self.proof(self.new, e.evidence[0].path, e.evidence[0].line)
                said = f"It now uses the {name} in {other.path}"
                return True, dict(text=said, was=was, now=now)
        said = f"It still says {name}, and what that leads to could not be found"
        return False, dict(text=said, path=src.path, line=said_at)

    def judge_call(self, src, dst, was, said_at):
        node, asks = takes(self.new, dst.id)
        calls = self.calls(self.new, src, dst)
        if not calls or asks is None:
            if not said_at:
                return True, dict(text=f"It no longer calls {dst.name}", was=was)
            said = f"It says {dst.name}, but the call could not be followed to it"
            return False, dict(text=said, path=src.path, line=said_at)
        for line, call in calls:
            wrong = meaning.misfit(asks, call)
            if wrong != "":
                said = wrong or "it hands over a list, whose length is not known"
                said = f"Whether its call to {dst.name} fits could not be told: {said}"
                return False, dict(text=said, path=src.path, line=line)
        line, call = calls[0]
        now = self.proof(self.new, src.path, line)
        text = f"What it hands to {dst.name} fits again"
        old_src = self.old.nodes.get(self.before_id(src.id))
        old_dst = self.old.nodes.get(self.before_id(dst.id))
        before = self.calls(self.old, old_src, old_dst) if old_src and old_dst else []
        same = [c for _, c in before] == [c for _, c in calls]
        if same:
            # The caller is as it was, so it is the other side that gave way.
            text = f"{dst.name} takes what this call hands over"
            now = self.proof(self.new, node.path, node.start_line)
        elif before:
            needed = [p.name for p in asks if p.needed]
            had = meaning.given(asks, before[0][1])
            came = [n for n in needed if n in meaning.given(asks, call) - had]
            if came:
                text = f"It now passes {meaning.listed(came)}"
        found = dict(text=text, was=was, now=now)
        change = self.altered.get(dst.id)
        deeper = {"signature", "optional", "types"}
        if change and any(a.kind not in deeper for a in change.aspects):
            found["still"] = (
                f"The call fits, but {dst.name} also works differently now. Reading "
                "code cannot tell whether the result is right, so test it"
            )
        return True, found

    def earlier(self, caller, target):
        """The line of the original that asked for something."""
        for e in self.leaving(self.old, caller):
            if e.dst == target:
                return self.proof(self.old, e.evidence[0].path, e.evidence[0].line)
        return None

    # The one graph.

    def find_unset(self):
        """Code that reads a name that nothing sets any more, so it fails there."""
        for path in self.readable:
            for name, line in self.unset(path):
                node = self.value(path, name, line)
                told = any(
                    b.path == path and b.asks == name for b in self.breaks.values()
                )
                if told or node.id in self.values:
                    continue
                held = [
                    n
                    for n in meaning.symbols(self.new, path).values()
                    if n.kind in CALLABLE and n.start_line <= line <= n.end_line
                ]
                src = min(
                    held,
                    key=lambda n: n.end_line - n.start_line,
                    default=self.home(path),
                )
                said = f"It reads {name}, and nothing sets that any more"
                self.haunt(node)
                self.links.append(self.link(src, node.id, "USES", line, 1))
                if self.note_break("name", src, node, line, said, path.endswith(".py")):
                    at = self.taken_out(path, name)
                    self.breaks[src.id, node.id].was = at

    def taken_out(self, path, name):
        """The first line with a name that the edits took away, which is what set it."""
        word = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
        a, b = (g.sources[path].splitlines() for g in (self.old, self.new))
        for tag, i1, i2, _, _ in SequenceMatcher(None, a, b, False).get_opcodes():
            for n in range(i1, i2):
                if tag != "equal" and word.search(a[n]):
                    return proof(self.old, path, n + 1)
        return None

    def unset(self, path):
        return unset(path, self.new.sources[path], self.old.sources[path])

    def join(self):
        nodes = dict(self.new.nodes)
        nodes.update(self.ghosts)
        known = {(e.src, e.dst): e for e in self.new.edges if e.kind not in NOTHING}
        for key, (node, status) in self.values.items():
            nodes[key] = node
            if status == "added":
                continue
            for g in (self.old, self.new) if status == "removed" else (self.new,):
                for user in mentions(g, node.path, node.name):
                    src = self.place_now(user)
                    if not src or (src.id, key) in known:
                        continue
                    line = meaning.uses(
                        src.path,
                        self.new.sources[src.path],
                        node.name,
                        src.start_line,
                        src.end_line,
                    )
                    if not line:
                        continue
                    sure = 1 if src.path == node.path else 0.7
                    told = "exact" if sure == 1 else "heuristic"
                    edge = self.link(src, key, "USES", line, sure, told)
                    known[src.id, key] = edge
                    self.links.append(edge)
                    if status == "removed":
                        said = f"It still uses {node.name}, which was removed"
                        self.note_break("value", src, node, line, said, sure == 1)
        # A link that was found broken replaces the same link in the new graph.
        fresh = {(e.src, e.dst) for e in self.links}
        edges = [e for e in self.new.edges if (e.src, e.dst) not in fresh]
        self.graph = Graph(
            id=self.new.id,
            name=self.new.name,
            nodes=nodes,
            edges=[*edges, *self.links],
            sources=self.new.sources,
            errors=self.new.errors,
            version=self.new.version,
            skipped=self.new.skipped,
            aside=self.new.aside,
            settings=self.new.settings,
        )
        self.net = network(self.graph)
        now = self.net.graph["handed"]
        self.net.graph["handed"] = now.also(handed(self.old))
        self.by_table = defaultdict(list)
        self.importers = defaultdict(list)
        for e in self.graph.edges:
            if e.kind == "READS":
                self.by_table[e.dst].append(e)
            elif e.kind == "IMPORTS" and self.graph.nodes[e.dst].path:
                self.importers[self.graph.nodes[e.dst].path].append(e)


# Following the effect --------------------------------------------------------


class Felt(BaseModel):
    share: float
    confidence: float
    distance: int
    hops: list[Hop]
    base: float  # how strong the edit itself is
    passed: float  # what the kinds of link let through
    broken: bool = False


def hop_over(j, e, src, dst, kind=""):
    """The step from some code to code that uses it."""
    kind = kind or e.kind
    a, b = j.graph.nodes[dst], j.graph.nodes[src]
    seen = e.evidence[0] if e.evidence else None
    wrong = j.breaks.get((src, dst))
    hop = Hop(
        # What was never code of its own, such as a name in a function, is only here.
        source=j.place(j.old.nodes.get(dst, a) if dst in j.ghosts else a),
        target=j.place(b),
        spreads=SPREADS.get(kind, "is used by"),
        kind=kind,
        version=j.version(seen.path if seen else b.path),
        path=seen.path if seen else b.path,
        line=seen.line if seen else b.start_line,
        snippet=seen.snippet if seen else "",
        confidence=e.confidence,
        resolution=e.resolution,
        broken=wrong.text if wrong else "",
    )
    if wrong:
        hop.path, hop.line, hop.snippet = wrong.path, wrong.line, wrong.snippet
    return hop


def way_in(j, src, dst):
    """From something that is used, through code that uses it, to where work enters.

    The shortest way, and to an API or page before any other kind of start. Each piece
    of code is passed once, so code that calls itself in a circle ends it.
    """
    if not j.net.has_edge(src, dst):
        return []
    came = {src: [hop_over(j, j.net[src][dst]["edge"], src, dst)]}
    queue, other = [src], []
    for at in queue:
        node = j.graph.nodes[at]
        if node.kind == "endpoint":
            return came[at]
        if is_entry(node) and node.kind not in ("file", "module"):
            other = other or came[at]
        for user in sorted(j.net.predecessors(at)):
            e = j.net[user][at]["edge"]
            if user in came or user == dst or e.kind in NOT_ON_THE_WAY:
                continue
            if j.graph.nodes[user].layer != "test":
                came[user] = [*came[at], hop_over(j, e, user, at)]
                queue.append(user)
    return other or came[src]


def spread(j, guessed=False):
    """How strongly each piece of code can feel the edits: the strongest way to it.

    An edited file that cannot be read is neither a start nor a step of a way, because
    what stands in it now is not known. With `guessed` its last readable version is
    used after all, for a list that says so.
    """
    felt, queue = {}, []
    order = 0
    changes = j.changes if guessed else j.known
    seeds = {c.id: c.strength for c in changes if c.status != "added"}
    # Where another version steps in, it works differently rather than not at all.
    seeds.update({i: 0.6 if i in j.replaced else 0.0 for i in j.ghosts})

    def push(key, share, state):
        nonlocal order
        order += 1
        heapq.heappush(queue, (-share, state["distance"], order, key, state))

    def step(e, src, dst, state, kind=None):
        """Passes an effect on from `dst`, along a link that `src` has to it."""
        if not guessed and j.graph.nodes[src].path in j.unread:
            return
        wrong = j.breaks.get((src, dst))
        kind = kind or e.kind
        first = state is None
        base = 1.0 if wrong else state["base"] if state else seeds[dst]
        if first and not base:
            return
        if not first and wrong and dst in seeds:
            return
        pass_on = 1.0 if wrong else PASSES_ON.get(kind, 0.8)
        far = 0 if kind in SAME_STEP and not first else 1
        distance = (state["distance"] if state else 0) + far
        if first and kind in SAME_STEP:
            distance = 1
        confidence = (state["confidence"] if state else 1.0) * e.confidence
        passed = (state["passed"] if state else 1.0) * pass_on
        share = base * passed * confidence * STEP ** (distance - 1)
        hop = hop_over(j, e, src, dst, kind)
        push(
            src,
            share,
            dict(
                share=share,
                confidence=confidence,
                distance=distance,
                base=base,
                passed=passed,
                hops=[*(state["hops"] if state else []), hop],
                broken=bool(wrong),
                loads=kind == "IMPORTS",
            ),
        )

    def onward(key, state):
        for src in j.net.predecessors(key):
            e = j.net[src][key]["edge"]
            wrong = (src, key) in j.breaks
            # Importing a module says little about using one thing in it.
            if e.kind == "IMPORTS" and not wrong:
                continue
            if e.kind in ("READS", "WRITES") and j.graph.nodes[key].kind in STORES:
                continue
            step(e, src, key, state)

    for src, dst in sorted(j.breaks):
        # Also where the edit is in the code that asks, not in what it asks for.
        if dst not in seeds:
            step(j.net[src][dst]["edge"], src, dst, None)
    for key in sorted(seeds):
        if key not in j.graph.nodes:
            continue
        onward(key, None)
        # Another function reads what this one now writes differently.
        change = j.altered.get(key)
        if change and any(a.kind == "statement" for a in change.aspects):
            # Whoever loads the file runs what stands outside its functions.
            for e in j.importers[change.path]:
                step(e, e.src, key, None, "IMPORTS")
        if change and any(a.kind == "data" for a in change.aspects):
            # What it wrote before counts too: its readers now wait for nothing.
            before = [
                e
                for e in j.old.edges
                if j.moved.get(e.src, e.src) == key and e.dst in j.graph.nodes
            ]
            tables = {}
            for e in [*j.graph.edges, *before]:
                if e.kind == "WRITES" and (e.src == key or e in before):
                    tables.setdefault(e.dst, e)
            for e in tables.values():
                shared(j, step, e, seeds[key], key, e in before)
    while queue:
        _, _, _, key, state = heapq.heappop(queue)
        if key in felt or key in j.ghosts:
            continue
        felt[key] = Felt(**{k: v for k, v in state.items() if k != "loads"})
        onward(key, state)
        node = j.graph.nodes[key]
        if state["loads"] and node.path.endswith(".py"):
            # The import fails, and so does everything that loads this file.
            for e in j.importers[node.path]:
                step(e, e.src, node.id, {**state, "broken": False}, "IMPORTS")
    return felt


def shared(j, step, e, base, key, earlier=False):
    """From a function that writes a table, or did before, to those that read it."""
    a, b = j.graph.nodes[key], j.graph.nodes[e.dst]
    seen = e.evidence[0]
    hop = Hop(
        source=j.place(a),
        target=j.place(b),
        spreads="writes to",
        kind="WRITES",
        version="original" if earlier else j.version(seen.path),
        path=seen.path,
        line=seen.line,
        snippet=seen.snippet,
        confidence=e.confidence,
        resolution=e.resolution,
    )
    state = dict(base=base, confidence=e.confidence, passed=1.0, distance=1, hops=[hop])
    for reader in j.by_table[e.dst]:
        if reader.src != key:
            step(reader, reader.src, e.dst, state)


def factors(f, change):
    """What an estimate was multiplied from, in the words of the screen."""
    first = f.hops[0]
    if first.broken:
        edit = "This link no longer works, so the effect is counted in full"
    else:
        strongest = max(
            change.aspects, key=lambda a: meaning.STRENGTH.get(a.kind, 0), default=None
        )
        edit = f"{change.name}: {strongest.text}" if strongest else change.name
        if change.status == "removed":
            edit = f"{change.name} was removed. Another version of it runs instead"
    steps = count(f.distance, "step")
    kinds = list(dict.fromkeys(h.spreads for h in f.hops))
    unsure = [h for h in f.hops if h.confidence < 1]
    return [
        Factor(name="The edit", percent=percent(f.base), why=edit),
        Factor(
            name="Distance",
            percent=percent(STEP ** (f.distance - 1)),
            why=f"{steps} away. Each step after the first keeps {round(STEP * 100)}%",
        ),
        Factor(
            name="Kind of link",
            percent=percent(f.passed),
            why=", then ".join(kinds),
        ),
        Factor(
            name="Certainty",
            percent=percent(f.confidence),
            why="Every link is stated in the source"
            if not unsure
            else f"{count(len(unsure), 'link')} on the way "
            f"{'is' if len(unsure) == 1 else 'are'} inferred, not stated",
        ),
    ]


def told(f):
    """One sentence on why a file is listed."""
    last, first = f.hops[-1], f.hops[0]
    if last.broken:
        return f"{last.target.name}: {last.broken[:1].lower()}{last.broken[1:]}"
    if len(f.hops) == 1:
        return f"{first.source.name} {first.spreads} {last.target.name}"
    names = [first.source.name, *(h.target.name for h in f.hops)]
    if len(names) > 5:
        names = [*names[:2], "…", *names[-2:]]
    return "The effect passes " + " → ".join(names)


def edited_files(j):
    """The files whose edit can be felt. A rename that every user follows cannot."""
    broken = {dst for _, dst in j.breaks}
    return {
        c.path
        for c in j.known
        if c.strength or c.status == "removed" or c.was in broken
    } | {b.path for b in j.breaks.values() if b.path in j.texts}


def by_file(j, felt, edited):
    """One entry for each file, by the piece of code in it that feels it most."""
    held = defaultdict(list)
    for key, f in felt.items():
        node = j.graph.nodes[key]
        if node.path and node.kind != "file":
            held[node.path].append((f, node))
    found = []
    # A file whose own functions behave differently is not downstream of itself.
    for path, rows in held.items():
        # Of two equal ways, the one through a call says more than an import.
        rows.sort(
            key=lambda r: (
                -r[0].share,
                r[0].distance,
                r[0].hops[-1].kind == "IMPORTS",
                r[1].start_line,
                r[1].id,
            )
        )
        f, _ = rows[0]
        broken = [r for r, _ in rows if r.broken]
        if path in j.texts and not broken and path in edited:
            inside = all(h.source.path == path for h in f.hops)
            if inside:
                continue
        near = any(r.distance == 1 for r, _ in rows)
        found.append(
            FileImpact(
                path=path,
                role="test" if rows[0][1].layer == "test" else "code",
                relation="broken" if broken else "direct" if near else "indirect",
                edited=path in j.texts,
                estimate=percent(f.share),
                confidence=percent(f.confidence),
                factors=factors(f, seed_of(j, f)),
                why=told(f),
                symbols=[
                    Touched(place=j.place(n), estimate=percent(r.share))
                    for r, n in rows[:12]
                ],
                trace=f.hops,
            )
        )
    found.sort(key=lambda x: (-x.estimate, x.relation != "broken", x.role, x.path))
    return found


def with_dead(j, listed, dead):
    """The affected files, with those that cannot load counted in full.

    An effect gets weaker with each step. A missing import does not: whatever needs the
    file that needs what is gone stops in the same way.
    """
    if not dead:
        return listed
    known = {f.path: f for f in listed}
    modules = {n.path: n for n in j.graph.nodes.values() if n.kind == "module"}
    gone = {}
    for (src, dst), b in sorted(j.breaks.items()):
        if j.net.has_edge(src, dst):
            hop = hop_over(j, j.net[src][dst]["edge"], src, dst)
            if hop.kind == "IMPORTS":
                gone.setdefault((b.path, b.line), hop)
            else:
                gone.setdefault((b.path, b.asks.rpartition(".")[2]), hop)
    ways = {}
    # Each one comes after the file that it needs.
    for s in dead:
        if s.path not in modules:
            continue
        last = None
        if s.steps == 1:
            last = gone.get((s.path, s.name or s.line))
        if not last and s.loads in modules:
            last = loading(j, modules, s)
            last.broken = f"It {s.why}"
            if s.why.startswith("needs"):
                last.broken += ", which cannot load"
        if not last:
            continue
        ways[s.path] = [*(ways.get(s.loads, []) if s.steps > 1 else []), last]
        was = known.get(s.path)
        known[s.path] = FileImpact(
            path=s.path,
            role=s.role,
            relation="broken",
            edited=s.path in j.texts,
            estimate=100,
            confidence=100,
            factors=[
                Factor(
                    name="Cannot load",
                    percent=100,
                    why=f"Line {s.line} {s.why}. Python stops there, so this is "
                    "certain and gets no weaker with distance",
                )
            ],
            why=f"Cannot load: line {s.line} {s.why}",
            symbols=was.symbols if was else [],
            trace=ways[s.path],
        )
    return sorted(
        known.values(),
        key=lambda x: (-x.estimate, x.relation != "broken", x.role, x.path),
    )


def last_of(path):
    """The name of a file, with its folder if every package has one of that name."""
    name = path.rpartition("/")[2]
    return "/".join(path.split("/")[-2:]) if name == "__init__.py" else name


# How many tests of each kind that fail for certain are named before others.
MOST_FAILING = 5


def failing_tests(j, ran, dead, failing, felt):
    """Tests that will fail, with the reason: one for each test file that cannot load,
    and those that surely run what is broken.

    These show the fault for certain. A test that only has a way to the edit can pass,
    as it need not get to the line that is broken.
    """
    stopped = {s.path for s in dead}
    sure = [
        i
        for i in failing
        if i in felt and is_test(j.new.nodes[i]) and file_of(i) not in stopped
    ]
    best = {}
    for t in ran:
        best.setdefault(t.path, t.id)
    for n in sorted(j.graph.nodes.values(), key=lambda n: n.start_line):
        if is_test(n) and n.kind in CALLABLE:
            best.setdefault(n.path, n.id)
    found = {
        best[s.path]: f"{last_of(s.path)} cannot load: it {s.why}"
        for s in [
            s
            for s in dead
            if s.role == "test"
            and s.path in best
            # It may be skipped before it gets there.
            and "importorskip(" not in j.new.sources[s.path]
        ][:MOST_FAILING]
    }
    for i in sure[:MOST_FAILING]:
        found[i] = f"It {failing[i]}"
    return found


def maybe_tests(j):
    """Tests that may run the edit, when the map has no way from any test to it.

    Code that is only called through a table or a framework looks untested. A test file
    that loads the edited one and speaks of the same things is the best guess then.
    """
    ids = {c.id for c in j.known if matters(j, c)}
    words = alike(j.graph, ids, "") if ids else {}
    if not words:
        return []
    modules = {n.path: n for n in j.graph.nodes.values() if n.kind == "module"}
    homes = sorted({j.graph.nodes[i].path for i in ids})
    loads, ways = {}, {}
    # Each file comes after the one that it loads.
    for s in needing(j, [(p, 0) for p in homes]):
        if s.loads in modules and s.path in modules:
            hop = loading(j, modules, s)
            loads[s.path], ways[s.path] = s, [*ways.get(s.loads, []), hop]
    found = [i for i in words if j.graph.nodes[i].path in loads]
    found.sort(key=lambda i: (loads[j.graph.nodes[i].path].steps > 1, -words[i], i))
    tests = []
    for i in found[:MOST_GUESSED]:
        s = loads[j.graph.nodes[i].path]
        home = last_of(file_of(ways[s.path][0].source.id))
        said = "Its file loads "
        said += home if s.steps == 1 else f"{last_of(s.loads)}, which needs {home},"
        tests.append(
            RunFirst(
                place=j.place(j.graph.nodes[i]),
                trace=ways[s.path],
                guess="No way from this test to the edited code was found. "
                f"{said} and speaks of the same things",
            )
        )
    return tests


def loading(j, modules, s):
    """The step from a file to one that loads it."""
    return Hop(
        source=j.place(modules[s.loads]),
        target=j.place(modules[s.path]),
        spreads=SPREADS["IMPORTS"],
        kind="IMPORTS",
        version=j.version(s.path),
        path=s.path,
        line=s.line,
        snippet=s.text,
        resolution="import",
    )


# Tests that are named without a link to the edit.
MOST_GUESSED = 3


def seed_of(j, f):
    key = f.hops[0].source.id
    known = j.altered.get(key) or j.altered.get(j.moved.get(key, ""))
    if known:
        return known
    n = f.hops[0].source
    return Altered(
        id=key, name=n.name, kind=n.kind, path=n.path, line=n.line, status="changed"
    )


def by_data(j, listed, edited):
    """COBOL programs that read what an edited one writes. No call leads to them."""
    seen, found = {f.path for f in listed} | j.texts.keys(), {}
    for path in sorted(edited):
        own = [c for c in j.known if c.path == path]
        own = [c for c in own if c.strength or c.status == "removed"]
        if not own:
            continue
        first = max(own, key=lambda c: c.strength)
        # A program whose code is gone writes nothing at all.
        base = first.strength or 1.0
        source = j.graph.nodes.get(first.id) or j.old.nodes.get(first.id)
        for reader, (name, e) in j.net.graph["handed"].data.get(path, {}).items():
            if reader in seen or reader in found or not source:
                continue
            node, at = j.graph.nodes[e.src], e.evidence[0]
            share = PASSES_ON["WRITES"] * PASSES_ON["READS"]
            found[reader] = FileImpact(
                path=reader,
                role="code",
                relation="indirect",
                estimate=percent(base * share),
                confidence=percent(e.confidence),
                factors=[
                    Factor(name="The edit", percent=percent(base), why=f"In {path}"),
                    Factor(
                        name="Kind of link",
                        percent=percent(share),
                        why=f"One writes {name}, and the other reads it. The jobs that "
                        "run them name this file",
                    ),
                ],
                why=f"{node.name} reads {name}, which {last_of(path)} writes",
                symbols=[],
                trace=[
                    Hop(
                        source=j.place(source),
                        target=j.place(node),
                        spreads="writes a file that is read by",
                        kind="READS",
                        version=j.version(at.path),
                        path=at.path,
                        line=at.line,
                        snippet=at.snippet,
                        confidence=e.confidence,
                        resolution=e.resolution,
                    )
                ],
            )
    return sorted(found.values(), key=lambda f: f.path)


def only_import(j, listed):
    """Files that load an edited file, without a link to what was edited in it."""
    seen = {f.path for f in listed} | j.texts.keys()
    felt = {}
    for path in j.texts:
        own = [c for c in j.known if c.path == path]
        base = max((c.strength for c in own), default=0)
        if not base:
            continue
        for e in j.importers[path]:
            node = j.graph.nodes[e.src]
            if node.path in seen or node.path in felt or node.path in j.unread:
                continue
            a, seen_at = j.graph.nodes[e.dst], e.evidence[0]
            hop = Hop(
                source=j.place(a),
                target=j.place(node),
                spreads=SPREADS["IMPORTS"],
                kind="IMPORTS",
                version=j.version(seen_at.path),
                path=seen_at.path,
                line=seen_at.line,
                snippet=seen_at.snippet,
                confidence=e.confidence,
                resolution=e.resolution,
            )
            felt[node.path] = FileImpact(
                path=node.path,
                role="test" if node.layer == "test" else "code",
                relation="import",
                estimate=percent(base * 0.1),
                confidence=percent(e.confidence),
                factors=[
                    Factor(name="The edit", percent=percent(base), why=f"In {path}"),
                    Factor(
                        name="Kind of link",
                        percent=10,
                        why="It imports the file, but no use of the edited code was found",
                    ),
                ],
                why=f"Imports {path}. No use of the edited code was found in it",
                symbols=[],
                trace=[hop],
            )
    return sorted(felt.values(), key=lambda f: f.path)


KINDS = {
    "endpoint": "API",
    "cics_txn": "Transaction",
    "jcl_job": "Job",
    "program": "Program",
}


def workflows(j, felt, unloaded=()):
    """What people and other systems start, when an edit can reach it."""
    found = []
    dead = {s.path for s in unloaded if not s.late}
    for key, f in felt.items():
        node = j.graph.nodes[key]
        if is_entry(node) and node.kind not in ("file", "module"):
            found.append(
                Workflow(
                    entry=j.place(node),
                    label="Page"
                    if node.name.startswith("PAGE ")
                    else KINDS.get(node.kind, "Entry point"),
                    estimate=percent(f.share),
                    broken=any(h.broken for h in f.hops),
                    trace=f.hops,
                )
            )
    for c in j.known:
        node = j.graph.nodes.get(c.id) or j.old.nodes.get(c.id)
        if node and is_entry(node) and c.status != "added" and node.kind != "module":
            if c.status == "removed" or c.strength:
                gone = c.status == "removed"
                found = [w for w in found if w.entry.id != c.id]
                found.append(
                    Workflow(
                        entry=j.place(node),
                        label=KINDS.get(node.kind, "Entry point"),
                        estimate=100 if gone else percent(c.strength),
                        broken=gone,
                        changed=True,
                        trace=[],
                    )
                )
    # Nothing in a file that cannot load starts, whatever way the edit takes to it.
    known = {w.entry.id: w for w in found}
    for node in j.graph.nodes.values() if dead else ():
        if node.path in dead and is_entry(node) and node.kind not in ("file", "module"):
            if w := known.get(node.id):
                w.estimate, w.broken, w.unloaded = 100, True, node.path
                continue
            found.append(
                Workflow(
                    entry=j.place(node),
                    label=KINDS.get(node.kind, "Entry point"),
                    estimate=100,
                    broken=True,
                    unloaded=node.path,
                    trace=[],
                )
            )
    # A function that only answers an address is the same thing to a user.
    named = {w.entry.id for w in found if w.entry.kind == "endpoint"}
    answers = {e.dst for e in j.graph.edges if e.kind == "ROUTES_TO" and e.src in named}
    found = [w for w in found if w.entry.id not in answers]
    return sorted(found, key=lambda w: (-w.estimate, w.entry.name))


# What is not known -----------------------------------------------------------


def unknowns(j, felt, listed):
    found = list(j.unknowns)
    g = j.graph
    # The draft is indexed from the text that was read, so it does not know of files
    # that never were.
    never = [e for e in j.old.errors if e.partition(": ")[0] not in j.old.sources]
    for path in [*never, *j.new.errors]:
        name, _, why = path.partition(": ")
        found.append(
            Unknown(
                kind="unread",
                text=f"{name} could not be read, so effects on it are not known",
                path=name if name in g.sources else "",
            )
        )
    if warning := gap(g.skipped, len(g.sources)):
        found.append(Unknown(kind="language", text=warning.rstrip(".")))
    elif g.skipped:
        rest = some([f"{n} {lang}" for lang, n in g.skipped.items()], 3)
        found.append(
            Unknown(
                kind="language",
                text=f"Files in other languages are not read: {rest}",
            )
        )
    # Calls out of the edited code whose target the source does not name.
    behaving = {c.id for c in j.known if c.strength or c.status == "added"}
    had = {
        (e.src, g_name(j.old, e)) for e in j.old.edges if e.resolution == "unresolved"
    }
    what = beyond(j.new)
    explained = {(b.path, b.line) for b in j.breaks.values()}
    for e in j.new.edges:
        if e.src not in behaving or e.resolution != "unresolved" or e.kind != "CALLS":
            continue
        name, at = g_name(j.new, e), e.evidence[0]
        if what(name) or (at.path, at.line) in explained:
            continue
        fresh = (e.src, name) not in had
        found.append(
            Unknown(
                kind="unresolved",
                text=f"{j.new.nodes[e.src].name} calls {name}, and nothing in the "
                f"project says what that is{' (new in this edit)' if fresh else ''}",
                path=at.path,
                line=at.line,
            )
        )
    # Files that name the code without a link that was found.
    known = {f.path for f in listed} | j.texts.keys()
    linked = defaultdict(set)
    for e in g.edges:
        if e.kind not in NOTHING:
            linked[g.nodes[e.src].path].add(e.dst)
    shared_names = defaultdict(int)
    for n in j.old.nodes.values():
        if n.kind in (*CALLABLE, "class"):
            shared_names[n.name] += 1
    for c in j.known:
        name = c.was_name or c.name
        telling = c.status != "added" and (c.strength or c.status != "changed")
        if (
            not telling
            or c.kind not in ("function", "method", "class", "value")
            or len(name) < 5
            or shared_names[name] > 1
        ):
            continue
        word = re.compile(rf"\b{re.escape(name)}\b")
        named = [
            p for p, text in g.sources.items() if p not in known and word.search(text)
        ]
        for p in named[:3]:
            line = next(
                i for i, r in enumerate(g.sources[p].splitlines(), 1) if word.search(r)
            )
            found.append(
                Unknown(
                    kind="mention",
                    text=f"{p} names {name}, but no link to it was found",
                    path=p,
                    line=line,
                )
            )
    found.extend(unopened(j, felt))
    # Whoever calls an API from another project cannot be seen from here.
    reached = [
        c
        for c in j.known
        if c.kind == "endpoint" and c.status != "added" or c.id in answering(j)
    ]
    for c in [c for c in reached if tells_outside(c)][:3]:
        found.append(
            Unknown(
                kind="outside",
                text=f"Programs outside this project that rely on {c.was_name or c.name} "
                "cannot be seen from here",
                path=c.path,
                line=c.line,
            )
        )
    unique = {(u.kind, u.text): u for u in found}
    order = ["syntax", "unread", "call", "unopened", "outside", "unresolved"]
    order += ["mention", "language"]
    return sorted(unique.values(), key=lambda u: order.index(u.kind))


def unopened(j, felt):
    """Files that are not in the map and name what was edited, or what feels it.

    Their uses are in no list of effects, so the edit can break them unseen.
    """
    if not j.graph.aside:
        return []
    asked = {}
    for c in j.known:
        if c.status != "added" and (c.strength or c.status != "changed"):
            asked[c.id] = (c.was_name or c.name, c.kind, c.path, False)
    for key, f in felt.items():
        node = j.graph.nodes[key]
        if f.share >= 0.3 and node.layer != "test":
            asked.setdefault(key, (node.name, node.kind, node.path, True))
    found = {}
    for key, (name, kind, path, follows) in asked.items():
        if kind == "endpoint":
            # A page asks for an address, whatever language it is written in.
            address = name.rpartition(" ")[2]
            named = [
                (p, a.names[address])
                for p, a in j.graph.aside.items()
                if len(address) > 3 and address in a.names
            ]
        elif kind in (*CALLABLE, "class", "value", "constant"):
            node = j.old.nodes.get(key) or j.graph.nodes.get(key)
            above = j.old.nodes.get(node.parent_id or "") if node else None
            owner = above.name if above and above.kind == "class" else ""
            named = uses(j.graph.aside, name, path, owner)
        else:
            continue
        what = f"{name}, which this edit reaches" if follows else name
        for place, line in named:
            text = (
                f"{place} names {what}. It may not work any more, and that cannot be "
            )
            text += f"checked: {WHY[j.graph.aside[place].why]}"
            found.setdefault(
                place, Unknown(kind="unopened", text=text, path=place, line=line)
            )
    listed = [found[p] for p in sorted(found)]
    if len(listed) > MOST_UNOPENED:
        rest = len(listed) - MOST_UNOPENED
        listed = listed[:MOST_UNOPENED]
        text = f"{rest} more files that are not in the map name what this edit reaches"
        listed.append(Unknown(kind="unopened", text=text))
    return listed


def answering(j):
    """Functions that answer an API."""
    return {e.dst for e in j.graph.edges if e.kind == "ROUTES_TO"}


def tells_outside(c):
    """Whether an edit shows in what an API takes or gives."""
    told = {"api", "signature", "returns", "types", "raises"}
    return c.status == "removed" or any(a.kind in told for a in c.aspects)


def g_name(g, e):
    return g.nodes[e.dst].qualname


# The score -------------------------------------------------------------------


def score(j, felt, reach, unknown, report, tested, held=()):
    """How likely the edit changes a result, times how far a mistake there would spread.

    What is broken for certain is at 100, and an edit that changes nothing is at 0."""
    behaves = [c for c in j.known if c.strength or c.status == "removed"]
    broken = len({b.path for b in j.breaks.values()})
    sure = any(b.sure for b in j.breaks.values())
    hidden = f"{some(sorted(j.unread))} cannot be read"
    known, answers = "", []
    if j.unread:
        known = f"{hidden}, so nothing that needs it can run"
    elif broken and sure:
        known = f"{count(broken, 'file')} {'uses' if broken == 1 else 'use'} code in a "
        known += "way that no longer works"
    odds, changed, all_of = chance("rules", True)
    if known:
        odds = 100
        answers.append(answer("chance", "Certain", known))
    elif behaves or broken:
        why = (
            "The AI was not asked about this draft. The static analysis sees that "
            f"something changes. That was right for {changed} of {all_of} edits we ran"
        )
        answers.append(answer("chance", f"{odds}%", why))
    else:
        odds = 0
        why = "Nothing that runs was changed"
        answers.append(answer("chance", "0%", why))
    percent = 0
    if behaves or broken or j.unread:
        nodes = [j.graph.nodes[a.id] for a in report.impact.affected]
        nodes = [n for n in nodes if n.layer != "test"]
        entries = [n for n in nodes if is_entry(n)]
        callers = [n for n in nodes if n.kind in CALLABLE and not is_entry(n)]
        mine = [i for i in report.impact.changed if i in j.graph.nodes]
        percent, spread = spread_of(
            j.graph, j.net, mine, report.impact.affected, entries, callers
        )
        if j.unread and not j.readable:
            spread = answer("spread", "Not known", f"{hidden}", False)
        answers.append(spread)
        ids = {c.id for c in behaves} | {a for a, _ in j.breaks}
        ids = sorted(i for i in ids if i in j.net and j.graph.nodes[i].layer != "test")
        harm = lasting(j.graph, j.net, ids, report.impact.affected)
        if report.design:
            harm += breaking(report.design.data)[:2]
        answers.append(harm_of(harm))
    else:
        harm = []
    found = grade(percent, harm, odds, known, answers)
    notes = [f"{len(held)} files cannot load what they need"] if len(held) > 1 else []
    code = [
        i
        for i in {c.id for c in behaves if c.kind in CALLABLE and c.status != "removed"}
        | {a for a, _ in j.breaks if j.graph.nodes[a].kind in CALLABLE}
        # The language itself calls a constructor, so no test of its own is asked for.
        if j.graph.nodes[i].layer != "test" and not implicit(j.graph.nodes[i])
    ]
    bare = [i for i in code if not tested.get(i)]
    if bare:
        notes.append(
            f"No test was found for {len(bare)} of {count(len(code), 'function')}, so "
            "nobody is told when it goes wrong"
        )
    open_ends = [u for u in unknown if u.kind != "language"]
    if not behaves and not j.unread and not broken:
        open_ends = [u for u in open_ends if u.kind in ("syntax", "call")]
    if open_ends:
        notes.append(f"{count(len(open_ends), 'thing')} could not be checked")
    total, level, says = found.score, found.level, found.says
    if broken and not known:
        total, level = max(HIGH, total), "High"
        says = "Some uses do not seem to fit any more. That is likely and not certain"
    elif not behaves and not known:
        level, says = "None", "Nothing that runs was changed"
    # Something outside the map uses this code. Nobody looked at what happens there.
    if level in ("Low", "None") and any(u.kind == "unopened" for u in open_ends):
        level = "Medium"
        says = "A file that CodeAtlas did not read names this code, so it is no lower"
    return Risk(
        score=total,
        level=level,
        says=says,
        answers=answers,
        notes=notes,
        provisional=f"{hidden}, so this is High whatever the edit does. It is scored "
        "again as soon as that is repaired"
        if j.unread
        else "",
    )


def after_answer(a, d):
    """The same risk once the AI has answered, or nothing if that tells nothing new.

    Only how likely the edit changes a result is different then. Whatever the AI says,
    code that is broken stays broken."""
    certain = any(x.says == "Certain" for x in a.risk.answers)
    if certain or a.breaks or d.status not in ("findings", "none"):
        return None
    sees = any(not f.doubts for f in d.findings)
    if d.findings and not sees:
        return None
    spread = next((x for x in a.risk.answers if x.key == "spread"), None)
    if not spread:
        # The rules see no change at all. An AI that does is worth a look, no more.
        return None
    odds, changed, all_of = chance("model", sees)
    why = (
        "The AI found a change, and what it said held up against the code. It was right "
        f"in {changed} of {all_of} such answers about edits we ran"
        if sees
        else "The AI expects no change. A result changed all the same after "
        f"{changed} of {all_of} such answers about edits we ran"
    )
    rest = [x for x in a.risk.answers if x.key != "chance"]
    answers = [answer("chance", f"{odds}%", why), *rest]
    harm = any(x.key == "harm" and x.says == "Yes" for x in rest)
    found = grade(int(spread.says.rstrip("%")), harm, odds, answers=answers)
    level, says = found.level, found.says
    if level == "Low" and a.risk.says.startswith("A file that"):
        level, says = "Medium", a.risk.says
    return a.risk.model_copy(
        update=dict(score=found.score, level=level, says=says, answers=answers)
    )


# Putting it together ---------------------------------------------------------


def counted(before, after):
    """Lines that were added and taken away."""
    added = removed = 0
    a, b = before.splitlines(), after.splitlines()
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, False).get_opcodes():
        if tag != "equal":
            removed += i2 - i1
            added += j2 - j1
    return added, removed


def explain(j, flows, listed, unknown, report, reach, held=(), unloaded=()):
    """The result in sentences, each with the places in the code that show it."""
    claims = []

    def claim(text, *places):
        claims.append(Claim(text=text, places=[p for p in places if p]))

    for d in j.unread.values():
        said = "What its edit changes or reaches is not known until that is repaired."
        if d.certain:
            said = "Nothing in it can run until that is repaired."
        claim(
            f"{d.path} cannot be read: {d.said}. {said}",
            Place(
                id="",
                name=d.path,
                kind="",
                path=d.path,
                line=d.line,
                version="draft",
            ),
        )
    if held:
        files = [h.path for h in held]
        claim(
            f"{some(files, 3)} {'needs' if len(files) == 1 else 'need'} it, so "
            f"{'that' if len(files) == 1 else 'those'} cannot load either.",
            *(
                Place(
                    id="",
                    name=h.path,
                    kind="",
                    path=h.path,
                    line=h.line,
                    version=j.version(h.path),
                )
                for h in held[:3]
            ),
        )
    for node in j.lost:
        users = [
            e
            for e in j.old.edges
            if e.dst == node.id and SPREADS.get(e.kind) and e.evidence
            if e.kind not in NOT_ON_THE_WAY and e.src != node.id
        ]
        if users:
            names = some([j.old.nodes[e.src].name for e in users])
            claim(
                f"{node.name} is not defined in the draft any more, and {names} "
                f"{'uses' if len({e.src for e in users}) == 1 else 'use'} it.",
                *(
                    Place(
                        id=e.src,
                        name=j.old.nodes[e.src].name,
                        kind=j.old.nodes[e.src].kind,
                        path=e.evidence[0].path,
                        line=e.evidence[0].line,
                    )
                    for e in users[:3]
                ),
            )
    if not j.readable:
        return Explanation(claims=claims)
    telling = [
        c
        for c in j.known
        if c.strength or c.kind != "value" and c.status != "changed" or c.id in j.ghosts
    ]
    telling.sort(key=lambda c: (c.status == "added", -c.strength))
    if not telling and not j.breaks:
        where = some(j.readable)
        if j.edits:
            claim(
                f"The edits to {where} change comments, layout or imports only. Nothing "
                "that runs behaves differently.",
            )
        return Explanation(claims=claims)
    for c in telling[:4]:
        at = Place(
            id=c.id,
            name=c.name,
            kind=c.kind,
            path=c.path,
            line=c.line,
            version=c.version,
        )
        what = {
            "renamed": f"{c.was_name} is now called {c.name}"
            if c.kind != "endpoint"
            else "An API changed",
            "moved": f"{c.name} moved to {c.path}",
            "removed": f"{c.name} was removed",
            "added": f"{c.name} is new",
            "changed": f"{c.name} changed",
        }[c.status]
        if c.aspects:
            said = [a.text[:1].lower() + a.text[1:] for a in c.aspects[:2]]
            what += ": " + "; ".join(said)
        claim(what + ".", at)
    if len(telling) > 4:
        claim(f"{count(len(telling) - 4, 'other piece')} of code changed as well.")
    # That whole files stop is worse than any single use in them.
    if dead := [s for s in unloaded if not s.late]:
        files = [s.path for s in dead]
        claim(
            f"{some(files, 3)} cannot load any more, so nothing in "
            f"{'it' if len(files) == 1 else 'them'} runs. Python stops at an import of "
            "something that is not there.",
            *(
                Place(
                    id="",
                    name=s.path,
                    kind="",
                    path=s.path,
                    line=s.line,
                    version=j.version(s.path),
                )
                for s in dead[:3]
            ),
        )
    first_in = {}
    for (src, dst), b in j.breaks.items():
        plain = j.net[src][dst]["edge"].kind != "IMPORTS"
        if b.path not in first_in or plain and not first_in[b.path][0]:
            first_in[b.path] = plain, b
    for _, b in list(first_in.values())[:3]:
        claim(
            f"{b.by} in {b.path} no longer works. {b.text}."
            if b.sure
            else f"{b.by} in {b.path} may no longer work. {b.text}.",
            Place(
                id="",
                name=b.by,
                kind="",
                path=b.path,
                line=b.line,
                version=b.version,
            ),
        )
    if len(first_in) > 3:
        rest = len(first_in) - 3
        claim(
            f"{count(rest, 'other file')} {'uses' if rest == 1 else 'use'} it in a way "
            "that no longer works."
        )
    for w in flows[:2]:
        if not w.trace or w.unloaded:
            continue
        names = [w.trace[0].source.name, *(h.target.name for h in w.trace)]
        claim(
            f"It reaches {w.label if w.label == 'API' else w.label.lower()} "
            f"{w.entry.name} by way of {' → '.join(names)}.",
            *(
                Place(
                    id="",
                    name=h.target.name,
                    kind="",
                    path=h.path,
                    line=h.line,
                    version=h.version,
                )
                for h in w.trace
            ),
        )
    if not listed:
        where = f" in {some(j.readable)}" if j.unread else ""
        claim(f"No other file was found to depend on what changed{where}.")
    if first := [t for t in report.tests if t.verb == "runs the change"][:3]:
        claim(
            f"Run {some([t.name for t in first], 3)} first.",
            *(
                Place(
                    id=t.id,
                    name=t.name,
                    kind=t.kind,
                    path=t.path,
                    line=t.line,
                    version=j.version(t.path),
                )
                for t in first
            ),
        )
    elif report.checks and not j.unread:
        c = report.checks[0]
        claim(
            f"No existing test reaches this. Start by writing one: {c.title}.",
            Place(
                id=c.node,
                name=c.title,
                kind="",
                path=c.path,
                line=c.line,
                version=j.version(c.path),
            ),
        )
    # The files that cannot be read were named first.
    unknown = [u for u in unknown if u.path not in j.unread]
    if unknown:
        u = unknown[0]
        more = f" and {len(unknown) - 1} more" if len(unknown) > 1 else ""
        claim(
            f"Not known: {u.text}{more}.",
            Place(
                id="",
                name=u.path,
                kind="",
                path=u.path,
                line=u.line,
                version="draft" if u.path in j.texts else "original",
            )
            if u.path
            else None,
        )
    return Explanation(claims=claims)


def analyse(g, files, rules="", watch=()):
    """Everything there is to say about some drafts of a project."""
    start = time.perf_counter()
    texts = accepted(g, files)
    key = fingerprint(g)
    old = before(g, key)
    edits = hashlib.sha256(repr(sorted(texts.items())).encode()).hexdigest()
    seen = tuple(sorted({(w.kind, w.caller, w.target) for w in watch}))
    found = recall(
        analyses, (key, edits, rules, seen), lambda: work(old, texts, rules, seen), 8
    )
    took = round(time.perf_counter() - start, 2)
    return found.model_copy(update={"seconds": took, "prefer": preferred(found)})


MOST_CALLS = 40


def baseline(g, path):
    """Whether the calls into a file fit, before anything is edited."""
    if path not in g.sources:
        raise Refused(f"{path} is not one of the files CodeAtlas read in this project")
    found = []
    for e in g.edges:
        src, dst = g.nodes[e.src], g.nodes[e.dst]
        if e.kind not in CALLING or dst.path != path or src.id == dst.id:
            continue
        node, asks = takes(g, dst.id)
        if asks is None:
            continue
        for ev in e.evidence:
            for call in meaning.calls_at(
                ev.path, g.sources[ev.path], ev.line, dst.name
            ):
                wrong = meaning.misfit(asks, call)
                # A decorator may hand over values too, and a guess may be wrong.
                sure = e.confidence > 0.7 and not meaning.shape(g, node).wrappers
                verdict = "fits" if wrong == "" else "broken" if wrong else "unsure"
                if verdict == "broken" and not sure:
                    verdict = "unsure"
                if wrong is None:
                    wrong = "it hands over a list, whose length is not known"
                found.append(
                    Fit(
                        caller=place(src),
                        target=place(dst),
                        call=proof(g, ev.path, ev.line),
                        verdict=verdict,
                        why=wrong,
                    )
                )
    rank = {"broken": 0, "unsure": 1, "fits": 2}
    found.sort(
        key=lambda f: (
            rank[f.verdict],
            g.nodes[f.caller.id].layer == "test",
            f.call.path,
            f.call.line,
        )
    )
    return Baseline(path=path, calls=found[:MOST_CALLS], count=len(found))


def work(old, texts, rules, watch=()):
    j = Joined(old, texts)
    resolved, unsettled = j.settle(watch)
    behaving = {c.path for c in j.changes if c.strength or c.status != "changed"}
    behaving |= {b.path for b in j.breaks.values()} | j.unread.keys()
    for path, text in texts.items():
        added, removed = counted(old.sources[path], text)
        error = j.unread.get(path)
        j.edits.append(
            FileChange(
                path=path,
                added=added,
                removed=removed,
                quiet=path not in behaving,
                problem=error.text if error else "",
                problem_line=error.line if error else 0,
                problem_column=error.column if error else 0,
            )
        )
    felt = spread(j)
    edited = edited_files(j)
    sure = Sure(j)
    failing = surely_failing(j, sure)
    unloaded = unloaded_files(j, sure, failing)
    dead = [s for s in unloaded if not s.late]
    listed = with_dead(j, by_file(j, felt, edited), dead)
    listed += by_data(j, listed, edited)
    importers = only_import(j, listed)
    flows = workflows(j, felt, unloaded)
    downstream = {f.path for f in listed} - edited
    certain = {s.path for s in dead} | {b.path for b in j.breaks.values() if b.sure}
    total = len(old.sources)
    files = len(edited | downstream)
    reach = Reach(
        percent=round(100 * files / total, 1) if total else 0,
        files=files,
        edited=len(edited),
        downstream=len(downstream),
        tests=sum(f.role == "test" for f in listed if f.path in downstream),
        total=total,
        importers=len(importers),
        certain=len(certain & downstream),
    )
    unknown = unknowns(j, felt, [*listed, *importers])
    report = full_report(j, felt, flows, rules)
    # Only tests that run the edit, not those that merely use the same words. When
    # nothing behaves differently, no test has anything to notice.
    ran = [t for t in report.tests if edited and t.verb == "runs the change"]
    # A test that was edited itself shows at once whether it still holds. One that was
    # taken out cannot be run, nor one that only a file leads to which cannot be read.
    mine = {c.id for c in j.known if c.strength and c.id in j.new.nodes}
    ran = [t for t in ran if t.id in felt or t.id in mine]
    reached = [i for i in report.impact.tests if i in felt or i in mine]
    fails = failing_tests(j, ran, dead, failing, felt)
    stops = {s.path for s in dead}
    others = [t for t in ran if t.path not in stops and t.id not in fails]
    ran = [*(step(j.graph, i) for i in fails), *others]
    for t in ran:
        t.verb = "runs the change"
    report.tests = ran
    report.test_count = len({*reached, *fails}) if ran else 0
    first = ran[:8]
    ways = {f.path: f.trace for f in listed}
    for (src, dst), b in j.breaks.items():
        b.trace = way_in(j, src, dst)
    repaired = {}
    for r in resolved:
        src, dst = (j.moved.get(i, i) for i in (r.caller, r.target))
        r.trace = way_in(j, src, dst)
        repaired[src] = r.trace[:1]
    tested = tested_by(j.graph, j.net)
    held = stopped_files(j) if j.unread else []
    risk = score(j, felt, reach, unknown, report, tested, held)
    align(report, risk, j)
    return Analysis(
        complete=not unsettled
        and not any(
            u.kind in ("syntax", "unread", "call", "unopened") for u in unknown
        ),
        measured="whole" if not j.unread else "part" if j.readable else "none",
        covers=j.readable,
        syntax=j.syntax,
        last_readable=last_readable(j, felt, listed, rules) if j.unread else None,
        stopped=held,
        unloaded=unloaded,
        way_back=way_back(old, texts, j.syntax.errors) if j.unread else None,
        edits=j.edits,
        changes=sorted(
            j.changes, key=lambda c: (-c.strength, c.status == "added", c.path, c.line)
        ),
        files=listed,
        importers=importers,
        workflows=flows,
        # Code before its tests, and what is certain before what is not.
        breaks=sorted(
            j.breaks.values(),
            key=lambda b: (
                any(f.path == b.path and f.role == "test" for f in listed),
                not b.sure,
                b.path,
                b.line,
            ),
        ),
        resolved=resolved,
        unsettled=unsettled,
        tests=[
            RunFirst(
                place=j.place(j.graph.nodes[t.id]),
                trace=ways[t.path] if t.path in stops else felt[t.id].hops,
                fails=fails[t.id],
            )
            if t.id in fails
            else RunFirst(
                place=j.place(j.graph.nodes[t.id]),
                # From the rule, not only from the caller that was repaired for it.
                trace=repaired.get(felt[t.id].hops[0].source.id, []) + felt[t.id].hops
                if t.id in felt
                else [],
            )
            for t in first
        ]
        or (maybe_tests(j) if edited else []),
        project_tests=sum(map(is_test, old.nodes.values())),
        unknowns=unknown,
        reach=reach,
        risk=risk,
        explanation=explain(j, flows, listed, unknown, report, reach, held, unloaded),
        report=report,
        picture=picture(j, felt),
    )


def last_readable(j, felt, listed, rules):
    """What had to do with the edited code before its file could not be read any more."""
    was = {i: f for i, f in spread(j, guessed=True).items() if i not in felt}
    found = {f.path for f in listed} | j.unread.keys()
    tests = full_report(j, was, workflows(j, was), rules, guessed=True)
    kept = [i for i in tests.impact.tests if i not in felt]
    return LastReadable(
        files=[f for f in by_file(j, was, found) if f.path not in found],
        tests=[
            RunFirst(place=j.place(j.graph.nodes[i]), trace=was[i].hops)
            for i in kept
            if i in was
        ][:8],
        test_count=len(kept),
    )


def stopped_files(j):
    """The files that need one with a syntax error, directly or through others.

    This is known for certain, unlike what the edit will do once it is repaired: a file
    cannot load while one that it loads cannot be parsed.
    """
    return needing(j, [(p, 0) for p in sorted(stopped(j.syntax))])


def packages(sources, path):
    """The `__init__.py` files that Python runs before it loads this one."""
    folder, found = path.rpartition("/")[0], []
    if path.endswith("/__init__.py"):
        folder = folder.rpartition("/")[0]
    while folder and folder + "/__init__.py" in sources:
        found.append(folder + "/__init__.py")
        folder = folder.rpartition("/")[0]
    return found


OUTSIDE = "outside of its functions"


class Sure:
    """What runs for certain in the edited project: in its files, and in a function."""

    def __init__(self, j):
        self.j = j
        self.loads, self.calls = {}, {}

    def read(self, kept, look, path):
        if path not in kept:
            try:
                kept[path] = look(self.j.new.sources[path])
            except (SyntaxError, ValueError, RecursionError, KeyError):
                kept[path] = {}
        return kept[path]

    def loading(self, path):
        """What a file reads while it is loaded, by name."""
        return self.read(self.loads, at_load, path)

    def lines(self, node, name):
        """The lines in which some code surely uses a name, whenever it runs."""
        if node.kind not in CALLABLE:
            asked = self.loading(node.path)
        else:
            asked = {}
            for (called, line), used in self.read(
                self.calls, at_call, node.path
            ).items():
                # The place of a decorated function may begin with its decorator.
                if called == node.name and node.start_line <= line <= node.end_line:
                    asked = used
                    break
        return {*asked.get(name, ()), *asked.get("." + name, ())}


def missing(j):
    """The uses that certainly fail, as (who, name, lines, what is wrong with them)."""
    for (src, dst), b in sorted(j.breaks.items()):
        if not b.sure or not b.path.endswith(".py") or b.path in j.unread:
            continue
        e = j.net[src][dst]["edge"] if j.net.has_edge(src, dst) else None
        if b.kind not in ("gone", "name", "call") or e and e.kind == "IMPORTS":
            continue
        name = b.asks.rpartition(".")[2]
        # A call that does not fit is wrong in its own line only.
        lines, why = {b.line}, f"uses {name} in a way that does not fit"
        if b.kind != "call":
            why = f"still uses {name}"
            lines |= {x.line for x in e.evidence if x.path == b.path} if e else set()
        yield src, dst, name, lines, why


def surely_failing(j, sure):
    """The functions that fail each time they are called, with the reason.

    From each one that uses what is gone, back through the calls that are certain. So a
    test in it does not only have a way to the edit: it will fail.
    """
    start = {}
    for src, _, name, lines, why in missing(j):
        node = j.new.nodes.get(src)
        if node and node.kind in CALLABLE and lines & sure.lines(node, name):
            start.setdefault(node.id, why)
    for (src, dst), b in sorted(j.breaks.items()):
        e = j.net[src][dst]["edge"] if j.net.has_edge(src, dst) else None
        node = j.new.nodes.get(src)
        if not e or e.kind != "IMPORTS" or not node or node.kind not in CALLABLE:
            continue
        if b.sure and b.path not in j.unread and b.line in sure.lines(node, IMPORTED):
            gone = f"imports what is gone from {last_of(file_of(dst))}"
            start.setdefault(node.id, gone)
    found = {}
    pass_on(j, sure, start, found)
    return found


def pass_on(j, sure, start, found):
    """Adds functions that fail to those already found, with all that surely call them."""
    queue = deque()
    for at, why in start.items():
        if at not in found and not replaced(j, j.new.nodes[at]):
            found[at] = why
            queue.append(at)
    users = defaultdict(list)
    for e in j.new.edges if queue else ():
        if e.kind == "CALLS" and e.resolution == "exact":
            users[e.dst].append(e)
    while queue:
        at = queue.popleft()
        node = j.new.nodes[at]
        name, asked = node.name, [at]
        if name == "__init__" and node.parent_id in j.new.nodes:
            # Making an object runs it.
            name, asked = j.new.nodes[node.parent_id].name, [at, node.parent_id]
        for e in [e for i in asked for e in users[i]]:
            user = j.new.nodes[e.src]
            if user.id in found or user.kind not in CALLABLE:
                continue
            if replaced(j, user) or not user.path.endswith(".py"):
                continue
            if {x.line for x in e.evidence} & sure.lines(user, name):
                near = found[at].startswith(("still", "uses", "imports"))
                found[user.id] = f"calls {name}, which " + (
                    found[at] if near else "cannot work any more"
                )
                queue.append(user.id)


def replaced(j, node):
    """Whether a test may put something else in the place of what it calls."""
    if not is_test(node):
        return False
    text = j.new.sources.get(node.path, "")
    own = "\n".join(text.splitlines()[node.start_line - 1 : node.end_line])
    skipped = "pytestmark" in text or "importorskip(" in text
    return skipped or "setattr(" in own or "patch" in own


def unloaded_files(j, sure, failing):
    """The files that cannot load because they ask for something the edits took away.

    Only in Python, and only what runs for certain when a file is loaded: an import at
    its top, or a use outside the functions. Within a function or a condition it fails
    later or not at all, and other languages find it when the program is built.
    """
    tests = {n.path for n in j.graph.nodes.values() if n.layer == "test"}
    first = {}

    def stop(path, line, loads, why, name=""):
        rows = j.new.sources[path].splitlines()
        row = rows[line - 1] if 0 < line <= len(rows) else " "
        if path not in first or line < first[path].line:
            first[path] = Stopped(
                path=path,
                loads=loads,
                line=line,
                text=row.strip()[:200],
                why=why,
                name=name,
                steps=1,
                role="test" if path in tests else "code",
            )

    for (src, dst), b in sorted(j.breaks.items()):
        e = j.net[src][dst]["edge"] if j.net.has_edge(src, dst) else None
        if not b.sure or not b.path.endswith(".py") or b.path in j.unread:
            continue
        rows, home = j.new.sources[b.path].splitlines(), file_of(dst)
        if e and e.kind == "IMPORTS" and 0 < b.line <= len(rows):
            if not rows[b.line - 1][:1].isspace():
                stop(b.path, b.line, home, f"imports what is gone from {last_of(home)}")
    for src, dst, name, lines, why in missing(j):
        path, asked = file_of(src), sure.loading(file_of(src))
        if now := lines & {*asked.get(name, ()), *asked.get("." + name, ())}:
            stop(path, min(now), file_of(dst) or path, f"{why}, {OUTSIDE}", name)
    for path in j.readable:
        if not path.endswith(".py"):
            continue
        for name, _ in j.unset(path):
            # Whatever sets it no more, the file stops where it reads it.
            if lines := sure.loading(path).get(name):
                stop(path, min(lines), path, f"still uses {name}, {OUTSIDE}", name)
        before = promised(j.old.sources[path]) if path in j.old.sources else []
        gone = [n for n in promised(j.new.sources[path]) if n not in before]
        for e in j.new.edges if gone else ():
            user = j.new.nodes[e.src].path
            if e.kind != "IMPORTS" or j.new.nodes[e.dst].path != path or user == path:
                continue
            for at in e.evidence:
                if at.path == user and re.match(r"from\s.*import\s*\*", at.snippet):
                    why = f"imports all that {last_of(path)} lists in __all__, and "
                    why += f"{gone[0]} is gone"
                    row = j.new.sources[user].splitlines()[at.line - 1]
                    if not row[:1].isspace():
                        stop(user, at.line, path, why, gone[0])

    def run_at_load():
        # A function that runs while a file is loaded, such as one that makes a table.
        for e in j.new.edges if failing else ():
            user, to = j.new.nodes[e.src], j.new.nodes[e.dst]
            if e.kind != "CALLS" or e.dst not in failing or e.resolution != "exact":
                continue
            if user.kind in CALLABLE or not user.path.endswith(".py"):
                continue
            if now := {x.line for x in e.evidence} & sure.lines(user, to.name):
                why = f"calls {to.name}, which {failing[e.dst]}"
                stop(user.path, min(now), to.path, why)

    run_at_load()
    ways = loaders(j)
    while True:
        found = needing(j, [(p, 1) for p in first], ways)
        # What cannot load also stops each function that imports it when it is called.
        # Such a function can run while another file is loaded, and stop that too.
        start = importing(j, sure, {*first, *(s.path for s in found if not s.late)})
        had = len(first)
        if start.keys() - failing.keys():
            pass_on(j, sure, start, failing)
            run_at_load()
        if len(first) == had:
            return [*first.values(), *found]


def importing(j, sure, dead):
    """The functions that surely import a file which cannot load, with the reason."""
    start = {}
    for e in j.new.edges if dead else ():
        user, to = j.new.nodes[e.src], j.new.nodes[e.dst]
        if e.kind != "IMPORTS" or to.path not in dead or user.kind not in CALLABLE:
            continue
        if not user.path.endswith(".py") or user.id in start:
            continue
        if {x.line for x in e.evidence} & sure.lines(user, IMPORTED):
            start[user.id] = f"imports {last_of(to.path)}, which cannot load"
    return start


def named_file(sources, path, row):
    """The file that an import at the top of a Python file names, if it is here.

    A link leads to where a name is defined. A file in between, which only passes the
    name on, has to load as well.
    """
    m = re.match(r"from\s+(\.*)([\w.]*)\s+import\b|import\s+([\w.]+)", row)
    if not m:
        return ""
    dots, parts = m[1] or "", (m[2] or m[3] or "").split(".")
    folders = path.split("/")[:-1]
    homes = [folders[:i] for i in range(len(folders), -1, -1)]
    if dots:
        homes = homes[len(dots) - 1 : len(dots)]
    else:
        # As in the index: the files of a package are not found by their names alone.
        homes = [h for h in homes if "/".join([*h, "__init__.py"]) not in sources]
        homes += [["src"]]
    for home in homes:
        at = "/".join(filter(None, [*home, *parts]))
        for file in (at + "/__init__.py", at + ".py"):
            if file in sources:
                return file
    return ""


def loaders(j):
    """For each file, those that load it: whether late, the line, and what it says."""
    nodes, users = j.new.nodes, defaultdict(dict)
    rows = {}
    for e in j.new.edges:
        if e.kind not in LOADS:
            continue
        src, dst = nodes[e.src].path, nodes[e.dst].path
        if src == dst or src not in j.new.sources:
            continue
        if src not in rows:
            rows[src] = j.new.sources[src].splitlines()
        for at in e.evidence:
            row = rows[src][at.line - 1] if 0 < at.line <= len(rows[src]) else ""
            # Within a function, or behind a condition.
            late = src.endswith(".py") and row[:1].isspace()
            # The import at the top of the file is the one that stops it.
            way = (late, at.line, row.strip()[:200])
            users[dst][src] = min(way, users[dst].get(src, way))
            if src.endswith(".py") and not late:
                between = named_file(j.new.sources, src, row)
                if between and between not in (src, dst):
                    users[between][src] = min(way, users[between].get(src, way))
    for path in j.new.sources:
        # Python loads the package around a file before the file itself.
        if path.endswith(".py"):
            for home in packages(j.new.sources, path):
                users[home].setdefault(path, (False, 1, ""))
    return users


def needing(j, waiting, ways=None):
    """The files that load some others, directly or through more files."""
    users = ways or loaders(j)
    tests = {n.path for n in j.new.nodes.values() if n.layer == "test"}
    waiting = deque(waiting)
    found, later, seen = [], {}, {p for p, _ in waiting}
    while waiting:
        path, steps = waiting.popleft()
        for user, (late, line, text) in sorted(users[path].items()):
            if user in seen:
                continue
            stop = Stopped(
                path=user,
                loads=path,
                line=line,
                text=text,
                why=f"needs {last_of(path)}"
                if text
                else f"is in a package, and {last_of(path)} cannot load",
                steps=steps + 1,
                role="test" if user in tests else "code",
                late=late,
            )
            if late:
                # Another way to this file may still be one that stops it at once.
                later.setdefault(user, stop)
                continue
            seen.add(user)
            found.append(stop)
            waiting.append((user, steps + 1))
    return [*found, *(stop for user, stop in later.items() if user not in seen)]


def matters(j, c):
    """Whether something else can feel this change. A value that is gone has no strength
    of its own, and all that used it feels it."""
    if c.id not in j.graph.nodes or c.status == "added":
        return False
    return bool(c.strength or c.status == "removed" or c.id in j.ghosts)


def feeling(felt):
    """What feels the edits, as the change report has it."""
    return [
        Affected(
            id=key,
            distance=max(1, f.distance),
            severity=round(f.share, 4),
            confidence=round(f.confidence, 4),
            path=[key, *(h.source.id for h in reversed(f.hops))],
        )
        for key, f in felt.items()
    ]


def full_report(j, felt, flows, rules, guessed=False):
    """The change report, made from both versions. It counts what the screen counts."""
    changes = j.changes if guessed else j.known
    ids = {c.id for c in changes if matters(j, c)} | j.ghosts.keys()
    wording = []
    for path, text in j.texts.items():
        a, b = j.old.sources[path].splitlines(), text.splitlines()
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, False).get_opcodes():
            if tag != "equal":
                wording += [*a[i1:i2], *b[j1:j2]]
    reading = Reading(
        ids=ids,
        broken=[f"{b.by} in {b.path}:{b.line}: {b.text}" for b in j.breaks.values()],
        wording="\n".join(wording),
    )
    here = [w.entry.id for w in flows if w.entry.id in j.graph.nodes]
    gone = [w.entry for w in flows if w.entry.id not in j.graph.nodes]
    report = build(
        j.graph,
        ids,
        j.net,
        reading,
        structure(j.old, j.new, rules)[0],
        recent=False,
        spread=(feeling(felt), here),
    )
    if gone:
        # An API that was taken out has no way left: it ends where it began.
        ends = [
            Step(
                id=e.id,
                name=e.name,
                kind=e.kind,
                path=e.path,
                line=e.line,
                verb="",
                changed=True,
            )
            for e in gone
        ]
        others = report.trails if here else []
        report.trails = [Trail(steps=[s], entry=True) for s in ends] + others
        report.trail_count = len(flows)
        if not report.impact.changed:
            names = some([e.name for e in gone])
            report.subject = gone[0].name if len(gone) == 1 else names
            report.advice = (
                f"{names} {'is' if len(gone) == 1 else 'are'} gone with this. Make "
                "sure that nobody outside this project still asks for it."
            )
    return report


def align(report, risk, j):
    """Has the full report give the same score as the rest of the screen."""
    report.impact.risk = risk.score
    report.impact.level = "Low" if risk.level == "None" else risk.level
    report.impact.says = risk.says
    report.impact.answers = risk.answers
    report.impact.reasons = [Reason(text=note) for note in risk.notes]
    if report.impact.changed and not j.breaks:
        # What to do was said for another score.
        users = relying(j.graph, report.impact)
        report.advice = verdict(
            report.impact.level, users, report.missing, report.test_count
        )
    if j.unread:
        report.advice = j.syntax.headline + "."
        if j.readable:
            report.advice += f" This report is about {some(j.readable)} only."
    report.markdown = markdown(report)


def picture(j, felt, most=160):
    """The part of the graph that the effect passes through."""
    keep = {c.id for c in j.changes if c.id in j.graph.nodes} | j.ghosts.keys()
    edges = {}
    for key, f in sorted(felt.items(), key=lambda x: -x[1].share)[:most]:
        keep.add(key)
        for h in f.hops:
            keep |= {h.source.id, h.target.id}
            e = j.net.get_edge_data(h.target.id, h.source.id)
            if e:
                edges[e["edge"].id] = e["edge"]
    nodes = [
        j.old.nodes.get(i, j.graph.nodes[i]) if i in j.ghosts else j.graph.nodes[i]
        for i in sorted(keep)
        if i in j.graph.nodes
    ]
    return Picture(nodes=nodes, edges=list(edges.values()))
