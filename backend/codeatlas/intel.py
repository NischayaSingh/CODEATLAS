import re
from itertools import islice, pairwise

import networkx as nx
from pydantic import BaseModel, Field

from .models import Edge, Graph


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


def network(g):
    net = nx.DiGraph()
    net.add_nodes_from(g.nodes)
    for e in g.edges:
        if e.kind not in {"CONTAINS", "CO_CHANGES"}:
            net.add_edge(e.src, e.dst, edge=e)
    return net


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
    ids = set()
    path = ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[4:].split("\t")[0].removeprefix("b/")
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
        if m:
            a = int(m[1])
            b = a + max(1, int(m[2] or 1)) - 1
            spans = [
                n
                for n in g.nodes.values()
                if n.path == path
                and n.kind not in {"file", "module"}
                and n.start_line <= b
                and n.end_line >= a
            ]
            ids.update(
                n.id for n in spans if not any(x.parent_id == n.id for x in spans)
            )
    return ids


def impact(g: Graph, ids):
    ids = sorted(set(ids) & g.nodes.keys())
    net = network(g)
    paths = (
        nx.multi_source_dijkstra_path(net.reverse(copy=False), ids, weight=None)
        if ids
        else {}
    )
    mx = max((n.metrics.fan_in for n in g.nodes.values()), default=1) or 1
    affected = []
    for i, p in paths.items():
        if i in ids:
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


def revision_diff(root, base, head):
    import subprocess

    def commit(ref):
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

    return subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--relative",
            "-U0",
            commit(base),
            commit(head),
            "--",
            ".",
        ],
        text=True,
        errors="replace",
    )
