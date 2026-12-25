import builtins
import re
from collections import defaultdict
from itertools import islice, pairwise

import networkx as nx
from pydantic import BaseModel, Field

from ..adapters.java import BUILTIN_HEADS
from ..models import Edge, Graph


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


class Impact(BaseModel):
    changed: list[str]
    affected: list[Affected]
    risk: int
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
CONTAINERS = {"domain", "package", "file", "module", "class"}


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
    net.graph["members"] = members
    return net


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


def diff_nodes(g, diff):
    changed = {}
    old_path = new_path = ""
    lines = diff.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line.startswith("--- "):
            old_path = line[4:].split("\t")[0].removeprefix("a/")
        elif line.startswith("+++ "):
            new_path = line[4:].split("\t")[0].removeprefix("b/")
        match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
        if not match:
            continue
        old, removed, new, added = (int(x or 1) for x in match.groups())
        listed = new
        if not added:
            # Git then gives the line before the removed ones.
            new += 1
        start = index
        # Removed lines have no number in the new file. They count against the
        # line above them, unless new lines replace them in the same place.
        gap = 0
        while index < len(lines) and (removed or added):
            prefix = lines[index][:1]
            if prefix == "\\":
                index += 1
                continue
            if prefix not in ("-", "+", " "):
                break
            if (
                prefix in ("-", " ")
                and not removed
                or prefix in ("+", " ")
                and not added
            ):
                break
            if prefix == "-" and new_path == "/dev/null":
                changed.setdefault(old_path, set()).add(old)
            elif prefix == "-":
                gap = max(1, new - 1)
            elif prefix == "+":
                gap = 0
                changed.setdefault(new_path, set()).add(new)
            elif gap:
                changed.setdefault(new_path, set()).add(gap)
                gap = 0
            if prefix != "+":
                old += 1
                removed -= 1
            if prefix != "-":
                new += 1
                added -= 1
            index += 1
        if gap:
            changed.setdefault(new_path, set()).add(gap)
        if index == start:  # Also accept the header-only hunk summaries.
            changed.setdefault(new_path, set()).add(listed)
    ids = set()
    for path, numbers in changed.items():
        nodes = [n for n in g.nodes.values() if n.path == path]
        for number in numbers:
            spans = [
                n
                for n in nodes
                if n.kind not in {"file", "module"}
                and n.start_line <= number <= n.end_line
            ]
            parents = {n.parent_id for n in spans}
            ids.update(n.id for n in spans if n.id not in parents)
            if not spans:
                ids.update(n.id for n in nodes if n.kind == "file")
    return ids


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


def impact(g: Graph, ids, net=None):
    ids = sorted(set(ids) & g.nodes.keys())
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
    return Impact(
        changed=ids,
        affected=affected,
        risk=round(100 * max((a.severity for a in affected), default=0)),
        entries=sorted(i for i in touched if g.nodes[i].is_entry_point),
        tests=sorted(i for i in touched if g.nodes[i].layer == "test"),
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
            resolve_commit(root, head),
            "--",
            ".",
        ],
        text=True,
        errors="replace",
    )
