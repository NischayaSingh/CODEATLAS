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
from collections import OrderedDict, defaultdict
from difflib import SequenceMatcher
from threading import Lock

from pydantic import BaseModel, Field

from ..indexing.coverage import gap
from ..indexing.engine import index, safe_parse
from ..indexing.store import workspace
from ..models import Edge, Evidence, Graph, Node
from . import meaning
from .basis import basis
from .guardian import structure
from .intel import (
    CALLABLE,
    STORES,
    Affected,
    Reading,
    Reason,
    beyond,
    count,
    is_entry,
    mentions,
    network,
    some,
    to_data,
)
from .meaning import Altered, Aspect
from .report import Report, build, markdown, tested_by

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
HIGH, MEDIUM = 60, 25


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
    trace: list[Hop]


class Break(BaseModel):
    """Code that no longer fits what it uses."""

    # The kind, who asks and for what, by their names in the original. A line that moves
    # leaves it the same.
    id: str
    kind: str  # call, gone, import or value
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
    # syntax, unread, call, outside, unresolved, mention or language
    kind: str
    text: str
    path: str = ""
    line: int = 0


class Part(BaseModel):
    name: str
    points: int
    most: int
    why: str


class Risk(BaseModel):
    score: int
    level: str
    parts: list[Part]


class Reach(BaseModel):
    percent: float
    files: int
    edited: int
    downstream: int
    tests: int  # how many of those downstream are tests
    total: int
    importers: int


class FileChange(BaseModel):
    path: str
    added: int
    removed: int
    quiet: bool
    problem: str = ""
    problem_line: int = 0


class Claim(BaseModel):
    text: str
    places: list[Place] = Field(default_factory=list)


class Explanation(BaseModel):
    mode: str = "offline"
    model: str = ""
    claims: list[Claim]
    note: str = ""


class Picture(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


class Analysis(BaseModel):
    revision: int = 0
    complete: bool
    edits: list[FileChange]
    changes: list[Altered]
    files: list[FileImpact]
    importers: list[FileImpact]
    workflows: list[Workflow]
    breaks: list[Break]
    resolved: list[Resolved]
    unsettled: list[Unsettled]
    tests: list[RunFirst]
    unknowns: list[Unknown]
    reach: Reach
    risk: Risk
    explanation: Explanation
    report: Report
    picture: Picture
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
        self.unread = {}
        sources = dict(old.sources)
        for path, text in texts.items():
            wrong = meaning.mistake(path, text, old.sources[path])
            if not wrong and path not in {e.partition(": ")[0] for e in old.errors}:
                if safe_parse((path, text))[1]:
                    wrong = (
                        1,
                        "CodeAtlas cannot follow it, though it may be correct",
                    )
            if wrong:
                # Left out, the whole file would look deleted.
                self.unread[path] = wrong
                self.unknowns.append(
                    Unknown(
                        kind="syntax",
                        text=f"{path} cannot be read: {wrong[1]}. Its last readable "
                        "version was used, so what this edit breaks is not known",
                        path=path,
                        line=wrong[0],
                    )
                )
            else:
                sources[path] = text
        self.readable = [p for p in texts if p not in self.unread]
        given = old.model_copy(update={"sources": sources})
        self.new = (
            index(None, given=given, passing=set(self.readable))
            if self.readable
            else old
        )
        self.changes, self.names = [], {}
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
        self.join()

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
        home = next(
            n for n in self.new.nodes.values() if n.path == path and n.kind != "file"
        )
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
            node = Node(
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
            text = f"Its value changed from {rows[0]} to {rows[1]}"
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
        rows = set()
        for tag, i1, i2, _, _ in SequenceMatcher(None, a, b, False).get_opcodes():
            if tag != "equal":
                rows |= set(range(i1 + 1, max(i2, i1 + 1) + 1))
        inner = {}
        nodes = meaning.symbols(self.old, path).values()
        for row in rows:
            held = [n for n in nodes if n.start_line <= row <= n.end_line]
            if held:
                nearest = min(held, key=lambda n: n.end_line - n.start_line)
                inner.setdefault(nearest.id, (nearest, row))
        for node, _ in inner.values():
            line, wrong = self.unread[path]
            said = f"Its edit cannot be read: {wrong} on line {line}"
            self.note(node, "changed", [Aspect(kind="unread", text=said, line=line)])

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
        now = defaultdict(set)
        for e in self.new.edges:
            now[e.src].add(e.dst)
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
            if path in self.unread:
                line, wrong = self.unread[path]
                said = f"{path} cannot be read now ({wrong}, line {line}), so this could not be checked again"
                return False, dict(text=said, path=path, line=line)
        src, dst = self.place_now(caller), self.place_now(target)
        name = last_name(self, target)
        was = self.earlier(caller, target)
        if not src:
            return True, dict(text="The code that asked for it was removed", was=was)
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
            settings=self.new.settings,
        )
        self.net = network(self.graph)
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
        source=j.place(j.old.nodes[dst] if dst in j.ghosts else a),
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


def spread(j):
    """How strongly each piece of code can feel the edits: the strongest way to it."""
    felt, queue = {}, []
    order = 0
    seeds = {c.id: c.strength for c in j.changes if c.status != "added"}
    # Where another version steps in, it works differently rather than not at all.
    seeds.update({i: 0.6 if i in j.replaced else 0.0 for i in j.ghosts})

    def push(key, share, state):
        nonlocal order
        order += 1
        heapq.heappush(queue, (-share, state["distance"], order, key, state))

    def step(e, src, dst, state, kind=None):
        """Passes an effect on from `dst`, along a link that `src` has to it."""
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
        for c in j.changes
        if c.strength or c.status == "removed" or c.was in broken
    } | {b.path for b in j.breaks.values() if b.path in j.texts}


def by_file(j, felt):
    """One entry for each file, by the piece of code in it that feels it most."""
    held = defaultdict(list)
    for key, f in felt.items():
        node = j.graph.nodes[key]
        if node.path and node.kind != "file":
            held[node.path].append((f, node))
    found = []
    # A file whose own functions behave differently is not downstream of itself.
    edited = edited_files(j)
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


def seed_of(j, f):
    key = f.hops[0].source.id
    known = j.altered.get(key) or j.altered.get(j.moved.get(key, ""))
    if known:
        return known
    n = f.hops[0].source
    return Altered(
        id=key, name=n.name, kind=n.kind, path=n.path, line=n.line, status="changed"
    )


def only_import(j, listed):
    """Files that load an edited file, without a link to what was edited in it."""
    seen = {f.path for f in listed} | j.texts.keys()
    felt = {}
    for path in j.texts:
        own = [c for c in j.changes if c.path == path]
        base = max((c.strength for c in own), default=0)
        if not base:
            continue
        for e in j.importers[path]:
            node = j.graph.nodes[e.src]
            if node.path in seen or node.path in felt:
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


def workflows(j, felt):
    """What people and other systems start, when an edit can reach it."""
    found = []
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
    for c in j.changes:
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
    # A function that only answers an address is the same thing to a user.
    named = {w.entry.id for w in found if w.entry.kind == "endpoint"}
    answers = {e.dst for e in j.graph.edges if e.kind == "ROUTES_TO" and e.src in named}
    found = [w for w in found if w.entry.id not in answers]
    return sorted(found, key=lambda w: (-w.estimate, w.entry.name))


# What is not known -----------------------------------------------------------


def unknowns(j, felt, listed):
    found = list(j.unknowns)
    g = j.graph
    for path in j.new.errors:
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
    behaving = {c.id for c in j.changes if c.strength or c.status == "added"}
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
    for c in j.changes:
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
    # Whoever calls an API from another project cannot be seen from here.
    reached = [
        c
        for c in j.changes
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
    order = ["syntax", "unread", "call", "outside", "unresolved", "mention", "language"]
    return sorted(unique.values(), key=lambda u: order.index(u.kind))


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


def score(j, felt, reach, flows, unknown, report, tested):
    """How soon this deserves a careful look. Six parts that add up to 100."""
    behaves = [c for c in j.changes if c.strength or c.status in ("removed", "renamed")]
    broken = len({b.path for b in j.breaks.values()})
    parts = []

    def part(name, points, most, why):
        parts.append(
            Part(name=name, points=min(most, max(0, round(points))), most=most, why=why)
        )

    if j.unread:
        part("Broken code", 35, 35, f"{some(sorted(j.unread))} cannot be read")
    else:
        part(
            "Broken code",
            25 + 5 * (broken - 1) if broken else 0,
            35,
            f"{count(broken, 'file')} {'uses' if broken == 1 else 'use'} code in a way "
            "that no longer works: 25 for the first, 5 for each more"
            if broken
            else "Every known use of the edited code still fits it",
        )
    top = max((w.estimate for w in flows), default=0)
    part(
        "Entry points",
        20 * top / 100,
        20,
        f"{count(len(flows), 'API, page or job', 'APIs, pages and jobs')} reached. "
        f"20 times the highest estimate, {top}%"
        if flows
        else "No API, page or job is reached",
    )
    around = set(felt) | {c.id for c in behaves} | {a for a, _ in j.breaks}
    around = {i for i in around if i in j.net and j.graph.nodes[i].layer != "test"}
    ways = (to_data(j.net, i, "WRITES") for i in sorted(around))
    writes = sorted({j.graph.nodes[way[-1]].name for way in ways if way})
    ruled = [r for r in report.rules if r.effect in ("changed", "depends")]
    if not behaves and not broken:
        writes, ruled = [], []
    said = [f"stored data is written ({some(writes)}): 8"] if writes else []
    said += (
        [f"{count(len(ruled), 'business rule')} in or after the edit: 7"]
        if ruled
        else []
    )
    part(
        "Critical work",
        8 * bool(writes) + 7 * bool(ruled),
        15,
        ("; ".join(said)[:1].upper() + "; ".join(said)[1:])
        if said
        else "No stored data or business rule is on the way",
    )
    part(
        "Reach",
        reach.downstream,
        10,
        f"{count(reach.downstream, 'file')} downstream: a point for each, up to 10",
    )
    code = [
        i
        for i in {c.id for c in behaves if c.kind in CALLABLE and c.status != "removed"}
        | {a for a, _ in j.breaks if j.graph.nodes[a].kind in CALLABLE}
        if j.graph.nodes[i].layer != "test"
    ]
    bare = [i for i in code if not tested.get(i)]
    part(
        "Tests",
        10 * len(bare) / len(code) if code else 0,
        10,
        f"No test was found for {len(bare)} of {count(len(code), 'function')} to check"
        if bare
        else "Tests reach all of it"
        if code
        else "Nothing to test",
    )
    open_ends = [u for u in unknown if u.kind != "language"]
    if not behaves and not j.unread and not broken:
        open_ends = [u for u in open_ends if u.kind in ("syntax", "call")]
    hard = any(u.kind in ("syntax", "unread") for u in open_ends)
    part(
        "Not known",
        (5 if hard else 0) + 2 * len(open_ends),
        10,
        f"{count(len(open_ends), 'thing')} could not be checked"
        if open_ends
        else "Nothing on the way was left unchecked",
    )
    total = sum(p.points for p in parts)
    high = broken or j.unread or total >= HIGH
    level = "High" if high else "Medium" if total >= MEDIUM else "Low"
    if not behaves and not broken and not j.unread and level == "Low" and not total:
        level = "None"
    return Risk(score=total, level=level, parts=parts)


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


def explain(j, flows, listed, unknown, report, reach):
    """The result in sentences, each with the places in the code that show it."""
    claims = []

    def claim(text, *places):
        claims.append(Claim(text=text, places=[p for p in places if p]))

    telling = [
        c
        for c in j.changes
        if c.strength or c.kind != "value" and c.status != "changed" or c.id in j.ghosts
    ]
    telling.sort(key=lambda c: (c.status == "added", -c.strength))
    if not telling and not j.breaks:
        where = some([e.path for e in j.edits])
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
        claim(f"{count(len(first_in) - 3, 'other file')} no longer work either.")
    for w in flows[:2]:
        if not w.trace:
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
        claim("No other file was found to depend on what changed.")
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
    elif report.checks:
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
    return found.model_copy(update={"seconds": round(time.perf_counter() - start, 2)})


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
    behaving |= {b.path for b in j.breaks.values()}
    for path, text in texts.items():
        added, removed = counted(old.sources[path], text)
        line, wrong = j.unread.get(path, (0, ""))
        j.edits.append(
            FileChange(
                path=path,
                added=added,
                removed=removed,
                quiet=path not in behaving,
                problem=wrong,
                problem_line=line,
            )
        )
    felt = spread(j)
    listed = by_file(j, felt)
    importers = only_import(j, listed)
    flows = workflows(j, felt)
    edited = edited_files(j)
    downstream = {f.path for f in listed} - edited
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
    )
    unknown = unknowns(j, felt, [*listed, *importers])
    report = full_report(j, felt, rules)
    # Only tests that run the edit, not those that merely use the same words. When
    # nothing behaves differently, no test has anything to notice.
    ran = [t for t in report.tests if edited and t.verb == "runs the change"]
    report.tests = ran
    report.test_count = len(report.impact.tests) if ran else 0
    first = [t for t in ran[:8] if t.id in felt]
    for (src, dst), b in j.breaks.items():
        b.trace = way_in(j, src, dst)
    repaired = {}
    for r in resolved:
        src, dst = (j.moved.get(i, i) for i in (r.caller, r.target))
        r.trace = way_in(j, src, dst)
        repaired[src] = r.trace[:1]
    tested = tested_by(j.graph, j.net)
    risk = score(j, felt, reach, flows, unknown, report, tested)
    align(report, risk, felt, j)
    return Analysis(
        complete=not unsettled
        and not any(u.kind in ("syntax", "unread", "call") for u in unknown),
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
                # From the rule, not only from the caller that was repaired for it.
                trace=repaired.get(felt[t.id].hops[0].source.id, []) + felt[t.id].hops,
            )
            for t in first
        ],
        unknowns=unknown,
        reach=reach,
        risk=risk,
        explanation=explain(j, flows, listed, unknown, report, reach),
        report=report,
        picture=picture(j, felt),
    )


def full_report(j, felt, rules):
    """The change report, made from both versions."""
    ids = {
        c.id
        for c in j.changes
        if c.id in j.graph.nodes
        and c.status != "added"
        and (c.strength or c.id in j.ghosts)
    } | j.ghosts.keys()
    # A module or class would count as everything inside it.
    ids = {i for i in ids if j.graph.nodes[i].kind != "module"}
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
    return build(
        j.graph, ids, j.net, reading, structure(j.old, j.new, rules)[0], recent=False
    )


def align(report, risk, felt, j):
    """Has the full report say the same as the rest of the screen."""
    report.impact.risk = risk.score
    report.impact.level = "Low" if risk.level == "None" else risk.level
    report.impact.reasons = [
        Reason(text=f"{p.name}: {p.why}", points=p.points) for p in risk.parts
    ]
    report.impact.affected = [
        Affected(
            id=key,
            distance=max(1, f.distance),
            severity=round(f.share, 4),
            confidence=round(f.confidence, 4),
            path=[key, *(h.source.id for h in reversed(f.hops))],
        )
        for key, f in felt.items()
    ]
    report.basis = basis(j.graph, j.net, report.impact, report.basis.unresolved)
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
        j.old.nodes[i] if i in j.ghosts else j.graph.nodes[i]
        for i in sorted(keep)
        if i in j.graph.nodes
    ]
    return Picture(nodes=nodes, edges=list(edges.values()))
