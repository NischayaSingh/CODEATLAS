import ast
from collections import deque

from pydantic import BaseModel, Field

from .models import Graph


class Stop(BaseModel):
    id: str
    label: str
    symbol: str
    line: int
    kind: str
    callees: list[str] = Field(default_factory=list)


class Road(BaseModel):
    src: str
    dst: str
    label: str = ""


class Diagram(BaseModel):
    stops: list[Stop] = Field(default_factory=list)
    roads: list[Road] = Field(default_factory=list)


def cfg(g: Graph, key: str):
    n = g.nodes[key]
    result = Diagram()
    if n.kind == "paragraph":
        from .adapters.cobol import paragraph_flow

        return paragraph_flow(g, n)
    if n.kind not in {"function", "method"}:
        return result
    func = next(
        (
            s
            for s in ast.walk(ast.parse(g.sources[n.path]))
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))
            and s.lineno == n.start_line
        ),
        None,
    )
    if not func:
        return result
    lines = g.sources[n.path].splitlines()
    calls = {ev.line: [] for e in g.edges if e.src == key for ev in e.evidence}
    for e in g.edges:
        if (
            e.src == key
            and e.kind in {"CALLS", "INSTANTIATES"}
            and e.resolution != "unresolved"
        ):
            for ev in e.evidence:
                calls[ev.line].append(e.dst)

    def block(stmts, after, loop=None):
        for s in reversed(stmts):
            i = f"{s.lineno}.{s.col_offset}"
            result.stops.append(
                Stop(
                    id=i,
                    label=lines[s.lineno - 1].strip(),
                    kind=type(s).__name__,
                    symbol=key,
                    line=s.lineno,
                    callees=calls.get(s.lineno, []),
                )
            )

            def road(dst, label="", src=i):
                if dst:
                    result.roads.append(Road(src=src, dst=dst, label=label))

            if isinstance(s, ast.If):
                road(block(s.body, after, loop), "true")
                road(block(s.orelse, after, loop), "false")
            elif isinstance(s, (ast.For, ast.AsyncFor, ast.While)):
                road(block(s.body, i, (i, after)), "iterate")
                road(block(s.orelse, after, loop), "done")
            elif isinstance(s, ast.Try):
                finish = block(s.finalbody, after, loop)
                road(block(s.body, block(s.orelse, finish, loop), loop), "try")
                for h in s.handlers:
                    road(
                        block(h.body, finish, loop),
                        ast.unparse(h.type) if h.type else "except",
                    )
            elif isinstance(s, (ast.With, ast.AsyncWith)):
                road(block(s.body, after, loop))
            elif isinstance(s, (ast.Break, ast.Continue)) and loop:
                road(loop[int(isinstance(s, ast.Break))])
            elif not isinstance(s, (ast.Raise, ast.Return)):
                road(after)
            after = i
        return after

    block(func.body, None)
    result.stops.reverse()
    return result


def explore(g, key, mode, depth, direction="both", hide_noise=False):
    d = Diagram()
    adjacency = {}
    for e in g.edges:
        if e.kind == "CONTAINS" or (
            mode != "Dependencies" and e.kind in {"IMPORTS", "INHERITS"}
        ):
            continue
        if mode != "Dependencies" or direction != "up":
            adjacency.setdefault(e.src, []).append((e.dst, e))
        if mode == "Dependencies" and direction != "down":
            adjacency.setdefault(e.dst, []).append((e.src, e))
    todo = deque([(key, 0)])
    seen = {key}
    links = set()
    while todo and len(d.stops) < 240:
        i, dist = todo.popleft()
        n = g.nodes[i]
        d.stops.append(
            Stop(id=i, label=n.name, symbol=i, line=n.start_line, kind=n.kind)
        )
        if dist >= depth:
            continue
        for other, e in adjacency.get(i, []):
            if hide_noise and g.nodes[other].layer in {"util", "test"}:
                continue
            if other not in seen:
                seen.add(other)
                todo.append((other, dist + 1))
            if e.id not in links:
                d.roads.append(Road(src=e.src, dst=e.dst, label=e.kind))
                links.add(e.id)
    ids = {s.id for s in d.stops}
    d.roads = [r for r in d.roads if r.src in ids and r.dst in ids]
    if mode == "Business":
        groups = {s.id: (g.nodes[s.id].path or s.symbol) for s in d.stops}
        grouped = {
            groups[s.id]: s.model_copy(
                update={
                    "id": groups[s.id],
                    "label": groups[s.id],
                    "kind": "Business step",
                }
            )
            for s in d.stops
        }
        edges = {
            (groups[r.src], groups[r.dst])
            for r in d.roads
            if groups[r.src] != groups[r.dst]
        }
        return Diagram(
            stops=list(grouped.values()),
            roads=[Road(src=a, dst=b) for a, b in sorted(edges)],
        )
    return d


class Message(BaseModel):
    source: str
    target: str
    source_layer: str
    target_layer: str
    label: str
    line: int
    depth: int
    cycle: bool
    fragment: str
    confidence: float


def sequence(g: Graph, key: str, depth: int, hide_noise: bool) -> list[Message]:
    outgoing = {}
    for e in g.edges:
        if e.kind not in {
            "ROUTES_TO",
            "CALLS",
            "READS",
            "WRITES",
            "HTTP_CALLS",
            "INSTANTIATES",
            "EXECUTES",
            "CALLS_PROGRAM",
            "PERFORMS",
            "GOTO",
        }:
            continue
        for ev in e.evidence:
            outgoing.setdefault(e.src, []).append((ev.line, e))
    result = []
    conditions = {}

    def fragment(n, line):
        if n.lang != "py" or n.path not in g.sources:
            return ""
        if n.path not in conditions:
            conditions[n.path] = [
                (s.lineno, s.end_lineno, "alt" if isinstance(s, ast.If) else "loop")
                for s in ast.walk(ast.parse(g.sources[n.path]))
                if isinstance(s, (ast.If, ast.While, ast.For, ast.AsyncFor))
            ]
        return next((kind for a, b, kind in conditions[n.path] if a <= line <= b), "")

    def visit(i, path):
        if len(path) > depth:
            return
        a = g.nodes[i]
        for line, e in sorted(outgoing.get(i, []), key=lambda p: p[0]):
            if len(result) >= 250:
                return
            b = g.nodes[e.dst]
            if hide_noise and b.layer in {"util", "test"}:
                continue
            cycle = b.id in path
            result.append(
                Message(
                    source=a.id,
                    target=b.id,
                    source_layer=a.layer,
                    target_layer=b.layer,
                    label=e.kind,
                    line=line,
                    depth=len(path),
                    cycle=cycle,
                    fragment=fragment(a, line),
                    confidence=e.confidence,
                )
            )
            if not cycle:
                visit(b.id, path + [b.id])

    visit(key, [key])
    return result
