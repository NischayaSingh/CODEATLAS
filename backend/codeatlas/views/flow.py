import ast
from collections import deque

from pydantic import BaseModel, Field

from ..models import Graph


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
    """Statement-level control flow for the procedure behind any selection."""
    from .statements import catches_all, procedure, statements

    result = Diagram()
    n = procedure(g, g.nodes[key])
    if not n:
        return result
    calls = {}
    for e in g.edges:
        if (
            e.src == n.id
            and e.kind
            in {"CALLS", "REFERS_TO", "INSTANTIATES", "PERFORMS", "CALLS_PROGRAM"}
            and e.resolution != "unresolved"
        ):
            for ev in e.evidence:
                calls.setdefault(ev.line, []).append(e.dst)

    taken = set()

    def number(stmts):
        """Give statements that share a line, as in `if (x) return;`, their own ids."""
        for s in stmts:
            while (s.line, s.col) in taken:
                s.col += 1
            taken.add((s.line, s.col))
            for _, body in s.branches:
                number(body)

    def block(stmts, after, loop=None):
        for s in reversed(stmts):
            i = f"{s.line}.{s.col}"
            result.stops.append(
                Stop(
                    id=i,
                    label=s.text if len(s.text) <= 140 else s.text[:139] + "…",
                    kind=s.name,
                    symbol=n.id,
                    line=s.line,
                    callees=calls.get(s.line, []),
                )
            )

            def road(dst, label="", src=i):
                if dst:
                    result.roads.append(Road(src=src, dst=dst, label=label))

            if s.kind == "if":
                for label, body in s.branches:
                    road(block(body, after, loop), label)
            elif s.kind == "switch":
                for label, body in s.branches:
                    road(block(body, after, loop), label[:30])
                if not any(catches_all(x) for x, _ in s.branches):
                    road(after, "otherwise")
            elif s.kind == "loop":
                inner = block(s.branches[0][1], i, (i, after))
                road(inner, s.branches[0][0])
                rest = s.branches[1][1] if len(s.branches) > 1 else []
                road(block(rest, after, loop), "done")
            elif s.kind == "try":
                parts = dict(s.branches[:2])
                finish = after
                handlers = s.branches[1:]
                if handlers and s.branches[-1][0] == "finally":
                    finish = block(s.branches[-1][1], after, loop)
                    handlers = s.branches[1:-1]
                success = finish
                if handlers and handlers[0][0] == "else":
                    success = block(parts["else"], finish, loop)
                    handlers = handlers[1:]
                road(block(s.branches[0][1], success, loop), "try")
                for label, body in handlers:
                    road(block(body, finish, loop), label)
            elif s.kind == "block":
                road(block(s.branches[0][1], after, loop))
            elif s.kind in {"break", "continue"} and loop:
                road(loop[int(s.kind == "break")])
            elif s.kind not in {"raise", "return"}:
                road(after)
            after = i
        return after

    body = statements(g, n)
    number(body)
    block(body, None)
    result.stops.sort(key=lambda s: tuple(map(int, s.id.split("."))))
    return result


def explore(g, key, mode, depth, direction="both", hide_noise=False):
    if mode == "Business":
        from .business import business

        return business(g, key)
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
            if hide_noise and (
                g.nodes[other].layer in {"util", "test"} or e.resolution == "unresolved"
            ):
                continue
            if other not in seen:
                seen.add(other)
                todo.append((other, dist + 1))
            if e.id not in links:
                d.roads.append(Road(src=e.src, dst=e.dst, label=e.kind))
                links.add(e.id)
    ids = {s.id for s in d.stops}
    d.roads = [r for r in d.roads if r.src in ids and r.dst in ids]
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
            "REFERS_TO",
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

    def woven(n, line):
        """The branch or loop around a line, for languages read by statement."""
        if n.id not in conditions:
            from .statements import statements

            spans = []
            queue = list(statements(g, n))
            while queue:
                s = queue.pop()
                if s.kind in ("if", "switch", "loop"):
                    spans.append((s.line, s.end, "loop" if s.kind == "loop" else "alt"))
                queue += [x for _, body in s.branches for x in body]
            conditions[n.id] = spans
        return next((kind for a, b, kind in conditions[n.id] if a <= line <= b), "")

    def fragment(n, line):
        if n.path not in g.sources:
            return ""
        if n.lang != "py":
            return woven(n, line)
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
            if hide_noise and (
                b.layer in {"util", "test"} or e.resolution == "unresolved"
            ):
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
