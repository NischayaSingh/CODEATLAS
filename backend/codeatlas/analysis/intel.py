import builtins
import re
from collections import defaultdict, deque
from itertools import islice, pairwise
from pathlib import PurePosixPath

import networkx as nx
from pydantic import BaseModel, Field

from ..adapters.java import BUILTIN_HEADS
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
    """The dependency graph. Building it is slow, so callers in a loop share one."""
    net = nx.DiGraph()
    net.add_nodes_from(g.nodes)

    def strength(e):
        # Code that reads and writes a table is best described as writing it.
        return e.confidence, e.kind == "WRITES"

    for e in g.edges:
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

    def notes(self):
        said = []
        if self.unknown:
            said.append(f"Not in the indexed code: {some(self.unknown, 4)}")
        if self.quiet and self.ids:
            said.append(
                f"Only comments, spacing, imports or new code in {some(self.quiet, 4)}"
            )
        if self.ids and not self.applied:
            said.append(
                "This diff is not in the indexed code yet, so anything it adds is "
                "not counted"
            )
        return said


def hunks(diff):
    """Each file in a diff, as (sign, old number, new number, text, gone, hunk)."""
    files = {}
    old_path = new_path = ""
    lines = diff.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line.startswith("--- "):
            old_path = line[4:].split("\t")[0].strip().removeprefix("a/")
        elif line.startswith("+++ "):
            new_path = line[4:].split("\t")[0].strip().removeprefix("b/")
        match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
        if not match:
            continue
        old, removed, new, added = (int(x or 1) for x in match.groups())
        gone = new_path == "/dev/null"
        found = files.setdefault(old_path if gone else new_path, [])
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
    return files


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


# The header of a function, in Python or Java.
DEFINED = re.compile(
    r"\s*(?:async\s+)?def\s+(\w+)"
    r"|\s*(?:public|private|protected|static)\b[^=;]*?(\w+)\s*\([^;]*$"
)


def defined(lines, sign):
    found = (DEFINED.match(row[3] or "") for row in lines if row[0] == sign)
    return {m[1] or m[2] for m in found if m}


def before_definition(texts):
    """A block that adds or removes a whole function leaves its neighbours alone."""
    for i, text in enumerate(texts):
        if DEFINED.match(text or ""):
            while i and re.match(r"\s*(@.*)?$", texts[i - 1]):
                i -= 1
            return texts[:i]
    return texts


# Lines that no running code depends on.
IDLE = re.compile(r"\W*$|#|//|/?\*|import\b|from\b.*\bimport\b|package\b")
DECLARED = re.compile(r"(\w+)\s*(?::[^=]+)?(?:=(?!=)|;)")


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


def outside(g, path, nodes, owner, number, text):
    """What a changed line reaches when no function contains it."""
    text = text.strip()
    if IDLE.match(text):
        return set()
    if text.startswith("@"):
        after = [n for n in nodes if number < n.start_line <= number + 12]
        first = min(after, key=lambda n: n.start_line, default=None)
        return {first.id} if first else owner
    if re.search(r"\b(class|interface|enum|record)\s+\w", text):
        return owner
    name = DECLARED.search(text)
    return (name and mentions(g, path, name[1])) or owner


def read_diff(g, diff):
    reading = Reading()
    fits = [0, 0]
    files = {}
    for path, lines in hunks(diff).items():
        known = path
        if path not in g.sources:
            # The diff may start higher up the tree than the project, or lower.
            ends = [p for p in g.sources if p.endswith("/" + path)]
            ends += [p for p in g.sources if path.endswith("/" + p)]
            known = ends[0] if len(ends) == 1 else ""
        if not known:
            if path:
                reading.unknown.append(path)
            continue
        files[known] = lines
        source = g.sources[known].splitlines()
        for sign, old, new, text, _, _ in lines:
            for side, number, skip in ((0, old, "+"), (1, new, "-")):
                if sign == skip or text is None:
                    continue
                here = source[number - 1] if number <= len(source) else None
                fits[side] += 1 if here == text else -1
    # A diff may be pasted before or after its change is made to the code.
    reading.applied = fits[1] >= fits[0]
    for path, lines in files.items():
        nodes = [n for n in g.nodes.values() if n.path == path]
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
                and path.endswith((".py", ".java"))
                and kinds <= {"class", "constant"}
            ):
                if "constant" in kinds:
                    text = next(g.nodes[i].name for i in inner) + " = 0"
                touched |= outside(g, path, nodes, inner or whole, number, text)
            else:
                touched |= inner or whole
        if reading.applied:
            # Code that still names a function this change takes away.
            for name in defined(lines, "-") - defined(lines, "+"):
                touched |= mentions(g, path, name)
        reading.ids |= touched
        if not touched:
            reading.quiet.append(path)
    return reading


def diff_nodes(g, diff):
    return read_diff(g, diff).ids


def link_breakdown(g: Graph):
    """How each relationship was established, or why it could not be.

    A link with no target in the index is "outside" when it points at an
    imported library, a language built-in, or a member a class inherits from a
    library. Only the rest are targets the analyzer does not know.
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
    language = set(dir(builtins)) | BUILTIN_HEADS

    def outside(name):
        parts = name.split(".")
        prefixes = {".".join(parts[:i]) for i in range(1, len(parts) + 1)}
        return bool(
            prefixes & libraries
            # Only the member itself: what `self.thing.run` reaches is unknown.
            or ".".join(parts[:-1]) in borrowed
            or parts[0] in language
        )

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


def weigh(g, net, changed, affected, tests):
    """Why a change is risky, as reasons whose points add up to the score."""
    from .rules import rules_in

    reasons = []

    def reason(points, text):
        reasons.append(Reason(points=points, text=text))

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
        kind = "API" if all(n.kind == "endpoint" for n in entries) else "entry point"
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
    if not tests and (code or users):
        reason(20 if entries or callers else 10, "No test was found that reaches it")
    elif tests:
        reason(0, f"{count(len(tests), 'test reaches', 'tests reach')} it")
    if not users and named:
        reason(0, "Nothing else in this project was found to use it")
    if any(a.confidence < 0.7 for a in affected if g.nodes[a.id].layer != "test"):
        reason(0, "Some of the links are inferred, so check them in the code")
    reasons.sort(key=lambda r: -r.points)
    return reasons


def is_entry(node):
    return node.is_entry_point and node.layer != "test"


def impact(g: Graph, ids, net=None):
    from ..indexing.webtests import is_test
    from ..views.statements import procedure

    # Changing an API means changing the code that answers it.
    ids = {
        (procedure(g, g.nodes[i]) or g.nodes[i]).id
        if g.nodes[i].kind in ("endpoint", "cics_txn")
        else i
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
    reasons = weigh(g, net, sorted(changed), affected, tests) if ids else []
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


def revision_diff(root, base, head):
    import subprocess

    return subprocess.check_output(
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
