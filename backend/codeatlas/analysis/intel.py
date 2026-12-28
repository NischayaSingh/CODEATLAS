import ast
import builtins
import re
from collections import defaultdict, deque
from itertools import islice, pairwise
from pathlib import Path, PurePosixPath

import networkx as nx
from pydantic import BaseModel, Field

from ..adapters.java import BUILTIN_HEADS, clean
from ..indexing.modules import READ as BY_ADDRESS
from ..indexing.modules import Modules
from ..models import Edge, Evidence, Graph


class Route(BaseModel):
    nodes: list[str]
    steps: list[Edge]
    directed: bool


class Affected(BaseModel):
    id: str
    distance: int
    severity: float
    confidence: float
    path: list[str]


class Reason(BaseModel):
    text: str
    # What it adds to the risk. Zero is worth knowing but raises nothing.
    points: int = 0


class Impact(BaseModel):
    changed: list[str]
    affected: list[Affected]
    risk: int
    level: str
    reasons: list[Reason]
    entries: list[str]
    tests: list[str]
    tables: list[str]


class Change(BaseModel):
    repo: str
    ids: list[str] = Field(default_factory=list)
    diff: str = ""
    base: str | None = None
    head: str | None = None


# Selecting one of these means everything inside it.
CONTAINERS = {"domain", "package", "file", "module", "class", "program"}
CALLABLE = {"function", "method", "paragraph", "program"}
STORES = {"table", "datafile", "common_block"}
# Links that say what code is built from rather than what it runs.
STRUCTURE = {"IMPORTS", "INHERITS", "COPIES"}
HIGH, MEDIUM = 65, 35


def network(g):
    """The dependency graph. Building it is slow, so callers in a loop share one.

    Calls recorded with `codeatlas trace` fill in what reading alone cannot see.
    """
    from ..live.traffic import recording

    net = nx.DiGraph()
    net.add_nodes_from(g.nodes)

    def strength(e):
        # Code that reads and writes a table is best described as writing it.
        return e.confidence, e.kind == "WRITES"

    # Recorded calls come first, so a link proven from the source replaces them.
    for e in [*(recording(g) or []), *g.edges]:
        if e.kind not in {"CONTAINS", "CO_CHANGES"}:
            known = net.get_edge_data(e.src, e.dst)
            if not known or strength(e) >= strength(known["edge"]):
                net.add_edge(e.src, e.dst, edge=e)
    members = defaultdict(list)
    for n in g.nodes.values():
        if n.parent_id:
            members[n.parent_id].append(n.id)
    for a, b in enters(g, members):
        if not net.has_edge(a, b):
            n = g.nodes[b]
            seen = Evidence(path=n.path, line=n.start_line, snippet=n.name)
            net.add_edge(
                a,
                b,
                edge=Edge(
                    id=f"{a}>{b}",
                    src=a,
                    dst=b,
                    kind="EXECUTES",
                    confidence=1,
                    resolution="exact",
                    evidence=[seen],
                ),
            )
    net.graph["members"] = members
    # Who touches stored data directly, and which code leads to them.
    for access in ("WRITES", "READS"):
        direct = {}
        for e in g.edges:
            if e.kind == access and g.nodes[e.dst].kind in STORES:
                direct.setdefault(e.src, e.dst)
        onward = dict.fromkeys(direct)
        queue = deque(direct)
        while queue:
            at = queue.popleft()
            for source in net.predecessors(at):
                if source not in onward and net[source][at]["edge"].kind not in (
                    STRUCTURE
                ):
                    onward[source] = at
                    queue.append(source)
        net.graph[access] = direct, onward
    return net


def enters(g, members):
    """Where control goes without a statement that says so."""
    for key, inside in members.items():
        owner = g.nodes.get(key)
        if not owner:
            continue
        nodes = [g.nodes[i] for i in inside]
        if owner.kind == "jcl_job":
            yield from ((key, n.id) for n in nodes if n.kind == "jcl_step")
        elif owner.kind == "program" and owner.lang == "cbl":
            first = min(
                (n for n in nodes if n.kind == "paragraph"),
                key=lambda n: n.start_line,
                default=None,
            )
            if first:
                yield key, first.id
        elif owner.kind == "class":
            # Creating an object runs its constructor.
            yield from (
                (key, n.id)
                for n in nodes
                if n.kind == "method" and n.name in ("__init__", owner.name)
            )


def to_data(net, start, access):
    """The shortest way from code to a store it writes or reads: ids, store last."""
    direct, onward = net.graph[access]
    if start not in onward:
        return []
    path = [start]
    while onward[path[-1]]:
        path.append(onward[path[-1]])
    return [*path, direct[path[-1]]]


def contents(g, ids, net):
    """The given symbols, with everything held by those that are containers."""
    found = set()
    todo = list(ids)
    while todo:
        i = todo.pop()
        if i not in found:
            found.add(i)
            if g.nodes[i].kind in CONTAINERS:
                todo.extend(net.graph["members"][i])
    return found


def directions(g: Graph, start, end, k=3):
    net = network(g)
    if start not in net or end not in net:
        return []
    directed = nx.has_path(net, start, end)
    search = net if directed else net.to_undirected(as_view=True)
    if not nx.has_path(search, start, end):
        return []
    return [
        Route(
            nodes=p,
            directed=directed,
            steps=[search[a][b]["edge"] for a, b in pairwise(p)],
        )
        for p in islice(nx.shortest_simple_paths(search, start, end), k)
    ]


class Reading(BaseModel):
    """What a diff says, matched against the indexed code."""

    ids: set[str] = Field(default_factory=set)
    # Files the project does not have: new ones, or a diff from somewhere else.
    unknown: list[str] = Field(default_factory=list)
    # Files where only comments, spacing or imports changed.
    quiet: list[str] = Field(default_factory=list)
    # Whether the indexed code already contains the change.
    applied: bool = True
    # Files that were deleted or moved, by the path they had.
    moved: list[str] = Field(default_factory=list)
    # Those of them that no other file refers to any more.
    unused: list[str] = Field(default_factory=list)
    # What it takes away while other code still uses it, as reasons.
    broken: list[str] = Field(default_factory=list)
    # The lines it adds and takes away in code that is not a test.
    wording: str = ""

    def notes(self):
        said = []
        if self.unknown:
            said.append(f"Not in the indexed code: {some(self.unknown, 4)}")
        if self.quiet and self.ids:
            said.append(
                f"Only comments, spacing, imports or new code in {some(self.quiet, 4)}"
            )
        if self.unused and self.ids:
            said.append(f"Nothing indexed still uses {some(self.unused, 4)}")
        if self.ids and not self.applied:
            said.append(
                "This diff is not in the indexed code yet, so anything it adds is "
                "not counted"
            )
        return said


class FileDiff(BaseModel):
    """What a diff says about one file."""

    # Both are empty paths when that side does not exist.
    old: str = ""
    new: str = ""
    # (sign, old number, new number, text, gone, hunk)
    lines: list[tuple] = Field(default_factory=list)
    # Without Git's own header, only its lines show that this is a diff.
    plain: bool = False

    @property
    def path(self):
        return self.new or self.old

    @property
    def gone(self):
        return not self.new

    @property
    def moved(self):
        return bool(self.old and self.new and self.old != self.new)


def named_path(text):
    """A path as Git writes it, which quotes what is not plain ASCII."""
    text = text.split("\t")[0].strip()
    if len(text) > 1 and text[0] == text[-1] == '"':
        try:
            text = ast.literal_eval("b" + text).decode(errors="replace")
        except (SyntaxError, ValueError):
            text = text[1:-1]
    return "" if text == "/dev/null" else re.sub(r"^[ab]/", "", text)


def file_diffs(diff):
    """Each file in a diff, also when it was only moved, deleted or is binary."""
    files = []
    now = None
    headed = False
    lines = diff.splitlines()
    index = 0

    def begin(plain=False):
        files.append(FileDiff(plain=plain))
        return files[-1]

    while index < len(lines):
        line = lines[index]
        index += 1
        if line.startswith("diff --git "):
            now, headed = begin(), True
            both = line[11:]
            if both.startswith('"'):
                names = re.findall(r'"(?:\\.|[^"\\])*"', both)
            else:  # the two halves are the same, unless the file was moved
                half = len(both) // 2
                names = [both[:half], both[half + 1 :]]
            if len(names) == 2:
                now.old, now.new = map(named_path, names)
        elif now and headed and line.startswith(("rename from ", "copy from ")):
            now.old = named_path(line.split(" from ", 1)[1])
            if line.startswith("copy"):
                now.old = ""  # the first file stays as it is
        elif now and headed and line.startswith(("rename to ", "copy to ")):
            now.new = named_path(line.split(" to ", 1)[1])
        elif now and headed and line.startswith("deleted file mode"):
            now.new = ""
        elif now and headed and line.startswith("new file mode"):
            now.old = ""
        elif line.startswith("--- "):
            if not headed or not now or now.lines:
                now, headed = begin(plain=True), False
            now.old = named_path(line[4:])
        elif line.startswith("+++ "):
            if not now or now.lines:
                now, headed = begin(plain=True), False
                now.old = named_path(line[4:])
            now.new = named_path(line[4:])
        match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
        if not match or not now:
            continue
        old, removed, new, added = (int(x or 1) for x in match.groups())
        found, gone = now.lines, now.gone
        start = index
        listed = new
        # Git gives the line before the place when a side is empty.
        new += not added
        old += not removed
        while index < len(lines) and (removed or added):
            sign, text = lines[index][:1], lines[index][1:]
            if sign == "\\":
                index += 1
                continue
            # Some editors strip the space from an empty unchanged line.
            sign = sign or " "
            if (
                sign not in "-+ "
                or (sign in "- " and not removed)
                or (sign in "+ " and not added)
            ):
                break
            found.append((sign, old, new, text, gone, start))
            if sign != "+":
                old += 1
                removed -= 1
            if sign != "-":
                new += 1
                added -= 1
            index += 1
        if index == start:  # Also accept the header-only hunk summaries.
            found.append(("+", old, listed, None, gone, start))
    return [f for f in files if f.path and (f.lines or not f.plain)]


def changed_lines(lines, applied):
    """Where a file's hunks touch the version that is indexed: (line, text) pairs."""
    mine, other = ("+", "-") if applied else ("-", "+")
    result = []
    # Lines only the other version has count against the line above them, unless
    # this version has lines of its own in the same place.
    gap = 0
    texts = []
    place = None

    def close():
        if gap:
            result.extend((gap, text) for text in before_definition(texts))

    for sign, old, new, text, gone, hunk in lines:
        number = new if applied else old
        if gone:
            result.append((old, text))
            continue
        if sign == other:
            if hunk != place:
                close()
                gap = 0
            if not gap:
                gap = max(1, number - 1)
                texts = []
            texts.append(text)
        else:
            if sign != mine or hunk != place:
                close()
            gap = 0
            if sign == mine:
                result.append((number, text))
        place = hunk
    close()
    return result


# The header of a function, in Python, Java, JavaScript, TypeScript or Solidity.
DEFINED = re.compile(
    r"\s*(?:async\s+)?def\s+(\w+)"
    r"|\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\b\s*\*?\s*(\w+)"
    r"|\s*modifier\s+(\w+)"
    r"|\s*(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?"
    r"(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|\w+\s*=>|(?:React\.)?(?:useCallback|memo)\()"
    r"|\s*(?:public|private|protected|static)\b[^=;]*?(\w+)\s*\([^;]*$"
    r"|\s*(?:async\s+)?(?!(?:if|for|while|switch|catch|return|function)\b)(\w+)"
    r"\s*\([^;]*\)\s*(?::[^{=]+)?\{\s*$"
)


def defined(lines, sign):
    found = (DEFINED.match(row[3] or "") for row in lines if row[0] == sign)
    return {next(filter(None, m.groups())) for m in found if m}


def before_definition(texts):
    """A block that adds or removes a whole function leaves its neighbours alone."""
    for i, text in enumerate(texts):
        if DEFINED.match(text or ""):
            while i and re.match(r"\s*(@.*)?$", texts[i - 1]):
                i -= 1
            return texts[:i]
    return texts


# Lines that no running code depends on.
IDLE = re.compile(
    r"\W*$|#|//|/?\*|import\b|from\b.*\bimport\b|package\b|pragma\b"
    r"|export\s*(?:type\s*)?(?:\*|\{[^}]*\}).*\bfrom\b|[\"']use \w+[\"']"
)
DECLARED = re.compile(r"(\w+)\s*(?::[^=]+)?(?:=(?![=>])|;)")


def mentions(g, path, name):
    """Functions that use a name defined outside any function in a file."""
    word = re.compile(rf"\b{re.escape(name)}\b")
    # Elsewhere it is reached through its file: config.LIMIT, FraudCheck.LIMIT.
    home = re.compile(rf"\b{re.escape(PurePosixPath(path).stem)}\b")
    files = {
        p: source.splitlines()
        for p, source in g.sources.items()
        if p == path or word.search(source) and home.search(source)
    }
    users = [
        n
        for n in g.nodes.values()
        if n.path in files
        and n.kind in CALLABLE
        and n.layer != "test"
        and any(map(word.search, files[n.path][n.start_line - 1 : n.end_line]))
    ]
    outer = {n.parent_id for n in users}
    return {n.id for n in users if n.id not in outer}


def in_decorator(lines, number):
    """Whether a line continues a decorator or annotation that began above it."""
    for start in range(number - 2, max(-1, number - 32), -1):
        above = lines[start].strip() if start < len(lines) else ""
        if above.startswith("@"):
            text = " ".join(lines[start : number - 1])
            return text.count("(") > text.count(")")
        if DEFINED.match(above) or above.startswith("class "):
            return False
    return False


def outside(g, path, nodes, owner, number, text):
    """What a changed line reaches when no function contains it."""
    text = text.strip()
    if text.startswith("@") or in_decorator(g.sources[path].splitlines(), number):
        after = [n for n in nodes if number < n.start_line <= number + 12]
        first = min(after, key=lambda n: n.start_line, default=None)
        return {first.id} if first else owner
    if IDLE.match(text):
        return set()
    if re.search(r"\b(class|interface|enum|record)\s+\w", text):
        return owner
    name = DECLARED.search(text)
    return (name and mentions(g, path, name[1])) or owner


def likeness(lines, source, exact):
    """How much of a file's hunks is found in a source, before or after the change."""
    best = 0
    held = set(source)
    for side, skip in ((1, "+"), (2, "-")):
        rows = [r for r in lines if r[0] != skip and (r[3] or "").strip()]
        # Some tools write line numbers that are a little off.
        same = sum(
            source[r[side] - 1 : r[side]] == [r[3]] if exact else r[3] in held
            for r in rows
        )
        best = max(best, same / len(rows) if rows else 0)
    return best


def indexed_path(g, path, change):
    """The project's own name for a path in a diff, or an empty string."""
    if not path or path in g.sources:
        return path
    # The diff may start higher up the tree than the project, or lower.
    found = [p for p in g.sources if p.endswith("/" + path)]
    found += sorted((p for p in g.sources if path.endswith("/" + p)), key=len)[-1:]
    if not any(r[3] for r in change.lines):
        return found[0] if len(found) == 1 and change.old and change.new else ""
    # Another file may have the same name, so its content has to match too.
    whole = not (change.old and change.new)
    alike = sorted(
        ((likeness(change.lines, g.sources[p].splitlines(), whole), p) for p in found),
        reverse=True,
    )
    needed = 1 if whole else 0.5
    if not alike or alike[0][0] < needed:
        return ""
    return "" if len(alike) > 1 and alike[1][0] == alike[0][0] else alike[0][1]


def patched(source, lines):
    """A file's text once a diff that is not in it yet has been applied."""
    gone = {r[1] for r in lines if r[0] == "-"}
    added = defaultdict(list)
    for sign, old, _, text, *_ in lines:
        if sign == "+" and text is not None:
            added[old].append(text)
    rows = source.splitlines()
    result = []
    for number in range(1, len(rows) + 2):
        result += added[number]
        if number <= len(rows) and number not in gone:
            result.append(rows[number - 1])
    return "\n".join(result)


# Languages whose files find each other by name, wherever they are.
BY_NAME = {".cbl", ".cob", ".cpy", ".jcl", ".f", ".for", ".f77", ".f90"}
FOLLOWED = BY_NAME | {".py", ".java", *BY_ADDRESS}
# The address in `import … from "./cart"`, `require("./cart")` and the like.
ADDRESSED = re.compile(
    r"""(?:\bfrom|\bimport|\brequire\s*\(|\bimport\s*\()\s*["']([^"'\n]+)["']"""
)


def importers(sources, path, settings=()):
    """Files that still refer to a file by the place it was in."""
    place = PurePosixPath(path)
    kind = place.suffix.lower()
    others = {p: s for p, s in sources.items() if p != path}
    if kind in BY_ADDRESS:
        before = Modules([*others, path], dict(settings))
        now = Modules(others, dict(settings))
        return {
            p
            for p, s in others.items()
            if p.endswith(BY_ADDRESS)
            and any(
                before.find(p, a) == path and not now.find(p, a)
                for a in ADDRESSED.findall(s)
            )
        }
    twins = [p for p in others if PurePosixPath(p).stem == place.stem]
    twins = [p for p in twins if PurePosixPath(p).suffix.lower() == kind]
    stem = re.escape(place.stem)
    if kind in BY_NAME:
        word = re.compile(rf"\b{stem}\b", re.IGNORECASE)
        return set() if twins else {p for p, s in others.items() if word.search(s)}
    if kind == ".java":
        word = re.compile(
            rf"\bimport\s+[\w.]*\b{re.escape(place.parent.name)}\.{stem}\b"
            if twins
            else rf"\b{stem}\b"
        )
        return {
            p
            for p, s in others.items()
            if p.endswith(".java") and word.search(clean(s))
        }
    if kind != ".py":
        return set()
    if place.stem == "__init__":
        place = place.parent
        stem = re.escape(place.name)
    # A module that became a package, or the other way round, is still found.
    if not stem or {
        str(place.with_suffix(".py")),
        f"{place.with_suffix('')}/__init__.py",
    } & (others.keys()):
        return set()
    names = rf"(?:\([^)]*\b{stem}\b|[^\n(]*\b{stem}\b)"
    above = re.escape(place.parent.name)
    far = (
        rf"^\s*(?:from|import)\s+[\w.]*\b{above}\.{stem}\b"
        rf"|^\s*from\s+[\w.]*\b{above}\s+import\s+{names}"
        if above
        else rf"^\s*(?:from|import)\s+{stem}\b"
    )
    near = (
        rf"^\s*from\s+\.{stem}\b|^\s*from\s+\.\s+import\s+{names}"
        rf"|^\s*(?:from|import)\s+{stem}\b"
    )
    found = set()
    for p, source in others.items():
        same = PurePosixPath(p).parent == place.parent
        if re.search(f"{far}|{near}" if same else far, source, re.MULTILINE):
            found.add(p)
    return found


def left_behind(g, sources, path, names):
    """Code that still uses what a file held, after it was moved or deleted."""
    names = names | {PurePosixPath(path).stem}
    word = re.compile(rf"\b(?:{'|'.join(map(re.escape, sorted(names)))})\b")
    files = importers(sources, path, g.settings)
    users = set()
    for p in files & g.sources.keys():
        lines = g.sources[p].splitlines()
        inside = [n for n in g.nodes.values() if n.path == p and n.layer != "test"]
        found = {
            n.id: n
            for n in inside
            if n.kind in CALLABLE
            and any(map(word.search, lines[n.start_line - 1 : n.end_line]))
        }
        outer = {n.parent_id for n in found.values()}
        # An import alone fails too, so then the file itself is what breaks.
        whole = {n.id for n in inside if n.kind == "file"}
        users |= (found.keys() - outer) or whole
    return files, users


def still_named(g, path, name):
    """Files that ask for a function by name although this file no longer has it."""
    word = re.escape(name)
    if path.endswith(BY_ADDRESS):
        modules = Modules(g.sources, g.settings)
        asked = re.compile(
            rf"""\{{[^}}]*\b{word}\b[^}}]*\}}\s*(?:from|=\s*require\s*\()\s*["']([^"'\n]+)"""
        )
        return {
            p
            for p, s in g.sources.items()
            if p != path
            and p.endswith(BY_ADDRESS)
            and word in s
            and any(modules.find(p, a) == path for a in asked.findall(s))
        }
    stem = re.escape(PurePosixPath(path).stem)
    names = rf"(?:\([^)]*\b{word}\b|[^\n(]*\b{word}\b)"
    asked = re.compile(rf"^\s*from\s+[\w.]*\b{stem}\s+import\s+{names}", re.MULTILINE)
    return {p for p, s in g.sources.items() if p != path and asked.search(s)}


def read_diff(g, diff):
    reading = Reading()
    fits = [0, 0]
    files = {}
    moves = []
    after = dict(g.sources)
    changes = []
    for change in file_diffs(diff):
        known = indexed_path(g, change.new, change)
        if known not in g.sources:
            known = indexed_path(g, change.old, change)
        if known not in g.sources:
            known = ""
        changes.append((change, known))
        if change.gone or change.moved:
            moves.append((change, known))
        if not known:
            prose = change.path.lower().endswith((".md", ".rst", ".txt"))
            if change.lines and not change.gone and not prose:
                reading.unknown.append(change.path)
            elif not change.gone:
                reading.quiet.append(change.path)
            continue
        sides = [[r[3] for r in change.lines if r[0] == s] for s in "-+"]
        if sides[0] and sides[0] == sides[1]:
            change.lines = []  # only the line endings differ
        files.setdefault(known, []).extend(change.lines)
        source = g.sources[known].splitlines()
        for sign, old, new, text, _, _ in change.lines:
            for side, number, skip in ((0, old, "+"), (1, new, "-")):
                if sign == skip or text is None:
                    continue
                here = source[number - 1] if number <= len(source) else None
                fits[side] += 1 if here == text else -1
    # A diff may be pasted before or after its change is made to the code.
    reading.applied = fits[1] >= fits[0]
    if not reading.applied or not any(fits):
        for change, known in changes:
            text = patched(after.pop(known), change.lines) if known else ""
            if change.new and (known or change.lines):
                place = change.new if known != change.new else known
                after[place] = text or "\n".join(r[3] or "" for r in change.lines)
    for change, known in moves:
        if PurePosixPath(change.old).suffix.lower() not in FOLLOWED:
            continue
        names = {n.name for n in g.nodes.values() if known and n.path == known}
        names |= defined(change.lines, "-")
        where, users = left_behind(g, after, change.old, names)
        reading.moved.append(change.old)
        reading.ids |= users
        if not where:
            reading.unused.append(change.old)
        else:
            reading.broken.append(
                f"It {'moves' if change.moved else 'deletes'} {change.old}, which "
                f"{some(sorted(where))} still {'uses' if len(where) == 1 else 'use'}"
            )
    for path, lines in files.items():
        nodes = [n for n in g.nodes.values() if n.path == path]
        if not nodes or nodes[0].layer != "test":
            said = [r[3] for r in lines if r[0] in "-+" and r[3]]
            reading.wording += "\n".join([*said, ""])
        whole = {n.id for n in nodes if n.kind == "file"}
        touched = set()
        for number, text in changed_lines(lines, reading.applied):
            spans = [
                n
                for n in nodes
                if n.kind not in {"file", "module"}
                and n.start_line <= number <= n.end_line
            ]
            parents = {n.parent_id for n in spans}
            inner = {n.id for n in spans if n.id not in parents}
            kinds = {g.nodes[i].kind for i in inner}
            if (
                text is not None
                and path.endswith((".py", ".java", *BY_ADDRESS))
                and kinds <= {"class", "constant"}
            ):
                if "constant" in kinds:
                    text = next(g.nodes[i].name for i in inner) + " = 0"
                touched |= outside(g, path, nodes, inner or whole, number, text)
            else:
                touched |= inner or whole
        if reading.applied:
            # Code that still names a function this change takes away.
            for name in sorted(defined(lines, "-") - defined(lines, "+")):
                touched |= mentions(g, path, name)
                where = still_named(g, path, name)
                kept = {n.name for n in nodes if n.kind not in ("module", "file")}
                if where and name not in kept:
                    reading.broken.append(
                        f"It takes {name} out of {path}, which {some(sorted(where))} "
                        f"still {'imports' if len(where) == 1 else 'import'}"
                    )
        reading.ids |= touched
        if not touched:
            reading.quiet.append(path)
    return reading


def diff_nodes(g, diff):
    return read_diff(g, diff).ids


def beyond(g: Graph):
    """Tells what a name with no target in the index is: library, language or "".

    A member that a class inherits from a library counts as the library's.
    """
    links = [e for e in g.edges if e.kind not in ("CONTAINS", "CO_CHANGES")]
    modules = [n for n in g.nodes.values() if n.kind == "module" and n.path]
    # A Python import is the project's own if its first name is; Java shares
    # first names such as `com` with libraries, so it is matched by package.
    own = {n.qualname.split(".")[0] for n in modules if n.lang == "py"}
    own |= {
        n.qualname.removesuffix(".<file>").rpartition(".")[0]
        for n in modules
        if n.lang == "java"
    } - {""}

    def inside(name):
        return any(name == p or name.startswith(p + ".") for p in own)

    libraries = {
        g.nodes[e.dst].qualname
        for e in links
        if e.kind == "IMPORTS" and e.resolution == "unresolved"
    }
    libraries = {name for name in libraries if not inside(name)}
    # Classes with a library somewhere above them.
    parents = defaultdict(set)
    borrowed = set()
    for e in links:
        if e.kind == "INHERITS":
            if e.resolution == "unresolved":
                borrowed.add(e.src)
            else:
                parents[e.dst].add(e.src)
    queue = list(borrowed)
    while queue:
        for child in parents[queue.pop()] - borrowed:
            borrowed.add(child)
            queue.append(child)
    borrowed = {g.nodes[i].qualname for i in borrowed}
    language = set(dir(builtins)) | BUILTIN_HEADS | {"address"}

    def told(name):
        parts = name.split(".")
        prefixes = {".".join(parts[:i]) for i in range(1, len(parts) + 1)}
        # Only the member itself: what `self.thing.run` reaches is unknown.
        if prefixes & libraries or ".".join(parts[:-1]) in borrowed:
            return "library"
        return "language" if parts[0] in language else ""

    return told


def link_breakdown(g: Graph):
    """How each relationship was established, or why it could not be.

    A link with no target in the index is "outside" when it leads into a library or
    the language itself. Only the rest are targets the analyzer does not know.
    """
    links = [e for e in g.edges if e.kind not in ("CONTAINS", "CO_CHANGES")]
    outside = beyond(g)
    found = dict.fromkeys(("proven", "inferred", "outside", "unknown"), 0)
    for e in links:
        if e.resolution == "heuristic":
            found["inferred"] += 1
        elif e.resolution != "unresolved":
            found["proven"] += 1
        elif outside(g.nodes[e.dst].qualname):
            found["outside"] += 1
        else:
            found["unknown"] += 1
    return found


def level(risk):
    return "High" if risk >= HIGH else "Medium" if risk >= MEDIUM else "Low"


def some(names, limit=2):
    names = list(dict.fromkeys(names))
    more = len(names) - limit
    last = f"{more} more" if more > 0 else names[-1] if names else ""
    first = names[:limit] if more > 0 else names[:-1]
    return f"{', '.join(first)} and {last}" if first else last


def count(n, one, many=""):
    return f"{n} {one if n == 1 else many or one + 's'}"


def weigh(g, net, changed, affected, tests, recent=None):
    """Why a change is risky, as reasons whose points add up to the score.

    The points were checked against later bug fixes in seven open-source projects;
    docs/RISK.md has the method and the results. A missing test did not tell where
    bugs were fixed later, so it is reported but adds no points.
    """
    from .rules import rules_in

    reasons = []

    def reason(points, text):
        reasons.append(Reason(points=points, text=text))

    # A test may write anything it likes: nothing outside the tests relies on it.
    changed = [i for i in changed if g.nodes[i].layer != "test"]
    if not changed:
        reason(0, "It only changes tests")
        return reasons
    named = [g.nodes[i].name for i in changed]
    code = [g.nodes[i] for i in changed if g.nodes[i].kind in CALLABLE]
    users = [
        g.nodes[a.id]
        for a in affected
        if g.nodes[a.id].layer != "test" and a.confidence
    ]
    entries = [n for n in [*(g.nodes[i] for i in changed), *users] if is_entry(n)]
    if entries:
        points = 25 if len(entries) > 4 else 20 if len(entries) > 1 else 15
        pages = [n.name.startswith("PAGE ") for n in entries]
        kind = "API" if all(n.kind == "endpoint" for n in entries) else "entry point"
        kind = "page" if all(pages) else "entry point" if any(pages) else kind
        reason(
            points,
            f"{count(len(entries), kind)} {'depends' if len(entries) == 1 else 'depend'}"
            f" on it: {some(n.name for n in entries)}",
        )
    callers = [n for n in users if n.kind in CALLABLE and not is_entry(n)]
    if callers:
        points = 15 if len(callers) > 19 else 10 if len(callers) > 4 else 5
        reason(
            points,
            f"{count(len(callers), 'other function')} "
            f"{'relies' if len(callers) == 1 else 'rely'} on it",
        )

    def stores(nodes, access):
        found = (to_data(net, n, access) for n in nodes)
        return [g.nodes[path[-1]].name for path in found if path]

    around = [n.id for n in [*callers, *entries]]
    itself = [i for i in changed if g.nodes[i].kind in STORES]
    for points, text, found in (
        (20, "It is stored data", [g.nodes[i].name for i in itself]),
        (20, "It leads to a write to", stores(changed, "WRITES")),
        (12, "Code that uses it writes to", stores(around, "WRITES")),
        (8, "It reads", stores(changed, "READS")),
        (5, "Code that uses it reads", stores(around, "READS")),
    ):
        if found:
            reason(
                points, f"{text}: {some(found)}" if itself else f"{text} {some(found)}"
            )
            break
    kinds = [r.kind for n in code[:200] for r in rules_in(g, n, own=True)]
    if "refusal" in kinds:
        reason(15, f"It enforces {count(kinds.count('refusal'), 'business rule')}")
    elif kinds:
        reason(8, f"It works out {count(len(kinds), 'result')} that other code uses")
    hardest = max(code, key=lambda n: n.metrics.complexity, default=None)
    if hardest and hardest.metrics.complexity >= 10:
        reason(
            10 if hardest.metrics.complexity >= 20 else 5,
            f"{hardest.name} is complex: {hardest.metrics.complexity} paths through it",
        )
    written = [n for n in code if n.kind in ("function", "method")]
    longest = max(written, key=lambda n: n.metrics.sloc, default=None)
    if longest and longest.metrics.sloc >= 15:
        lines = longest.metrics.sloc
        reason(25 if lines >= 30 else 15, f"{longest.name} is long: {lines} lines")
    often, times = recent(written) if recent and written else (None, 0)
    if times:
        said = "once" if times == 1 else f"{times} times"
        reason(
            20 if times > 1 else 10,
            f"{often.name} was changed {said} in the last year",
        )
    if not tests and (code or users):
        reason(0, "No test was found that reaches it")
    elif tests:
        reason(0, f"{count(len(tests), 'test reaches', 'tests reach')} it")
    if not users and named:
        reason(0, "Nothing else in this project was found to use it")
    if any(a.confidence <= 0.7 for a in affected if g.nodes[a.id].layer != "test"):
        reason(0, "Some of the links are inferred, so check them in the code")
    reasons.sort(key=lambda r: -r.points)
    return reasons


def is_entry(node):
    return node.is_entry_point and node.layer != "test"


def impact(g: Graph, ids, net=None, recent=None):
    """What relies on some code. `recent` counts its changes in the last year; False
    leaves that out, which is quicker for many questions in a row."""
    from ..indexing.webtests import is_test
    from ..views.statements import procedure
    from .history import past

    # Changing an API means changing the code that answers it.
    def answers(i):
        found = procedure(g, g.nodes[i])
        if found:
            return found.id
        # A class can answer too, as Django's class-based views do.
        lead = (e.dst for e in g.edges if e.src == i and e.kind == "ROUTES_TO")
        return next((j for j in lead if g.nodes[j].path), i)

    ids = {
        answers(i) if g.nodes[i].kind in ("endpoint", "cics_txn") else i
        for i in set(ids) & g.nodes.keys()
    }
    # And changing a setting means changing the code that reads it.
    for i in [i for i in ids if g.nodes[i].kind == "constant"]:
        ids |= mentions(g, g.nodes[i].path, g.nodes[i].name)
    ids = sorted(ids)
    net = net or network(g)
    changed = contents(g, ids, net)
    paths = (
        nx.multi_source_dijkstra_path(
            net.reverse(copy=False), sorted(changed), weight=None
        )
        if ids
        else {}
    )
    mx = max((n.metrics.fan_in for n in g.nodes.values()), default=1) or 1
    affected = []
    for i, p in paths.items():
        if i in changed:
            continue
        back = list(reversed(p))
        conf = min(net[a][b]["edge"].confidence for a, b in pairwise(back))
        n = g.nodes[i]
        score = (
            0.4 / (len(p) - 1)
            + 0.25 * conf
            + 0.2 * n.metrics.fan_in / mx
            + 0.15 * n.is_entry_point
        )
        affected.append(
            Affected(
                id=i,
                distance=len(p) - 1,
                severity=round(score, 4),
                confidence=conf,
                path=back,
            )
        )
    affected.sort(key=lambda a: (a.distance, -a.severity, a.id))
    touched = set(paths)
    tests = sorted(i for i in touched if is_test(g.nodes[i]))
    if recent is None:
        recent = past(g)
    reasons = weigh(g, net, sorted(changed), affected, tests, recent) if ids else []
    risk = min(100, sum(r.points for r in reasons))
    return Impact(
        changed=ids,
        affected=affected,
        risk=risk,
        level=level(risk),
        reasons=reasons,
        entries=sorted(i for i in touched if is_entry(g.nodes[i])),
        tests=tests,
        tables=sorted(
            {
                e.dst
                for e in g.edges
                if e.src in touched and g.nodes[e.dst].kind == "table"
            }
        ),
    )


def resolve_commit(root, ref):
    import subprocess

    if not ref or ref.startswith("-") or len(ref) > 250:
        raise ValueError("Invalid revision")
    run = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "rev-parse",
            "--verify",
            "--end-of-options",
            ref + "^{commit}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode:
        raise ValueError("Unknown revision")
    return run.stdout.strip()


# The files as they are on disk, with changes that are not committed yet.
WORKING = "working copy"
SAME = (
    "The code is the same in these two versions. Pick an earlier one to compare with."
)


def untracked(root):
    """Files that Git does not follow yet, written the way it writes a new file."""
    import subprocess

    names = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--others", "--exclude-standard", "-z"],
        capture_output=True,
        check=False,
    ).stdout.decode(errors="replace")
    parts = []
    for name in filter(None, names.split("\0")[:500]):
        path = Path(root) / name
        parts += [f"diff --git a/{name} b/{name}", "new file mode 100644"]
        if (
            # A migration is no code that is read, but says what happens to the data.
            path.suffix.lower() in {*FOLLOWED, ".sql"}
            and path.is_file()
            and path.stat().st_size <= 1_000_000
        ):
            rows = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            parts += ["--- /dev/null", f"+++ b/{name}", f"@@ -0,0 +1,{len(rows)} @@"]
            parts += ["+" + row for row in rows]
    return "".join(part + "\n" for part in parts)


def revision_diff(root, base, head):
    import subprocess

    patch = subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "core.quotepath=off",
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--relative",
            "-U0",
            resolve_commit(root, base),
            *([] if head == WORKING else [resolve_commit(root, head)]),
            "--",
            ".",
        ],
        text=True,
        errors="replace",
    )
    return patch + untracked(root) if head == WORKING else patch
