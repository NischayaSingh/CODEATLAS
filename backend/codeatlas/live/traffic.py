import hashlib
import json
import runpy
import sys
from collections import Counter
from pathlib import Path

from pydantic import BaseModel

from ..indexing.engine import db, index
from ..models import Edge, Evidence


class Traffic(BaseModel):
    observed: list[Edge]
    dynamic: list[str]
    unobserved: list[str]


def version(g):
    return hashlib.sha256(json.dumps(g.sources, sort_keys=True).encode()).hexdigest()


def recording(g):
    """Calls seen while this exact code ran, or None if it was never recorded."""
    from ..indexing.store import workspace

    if workspace.get():
        return None
    with db() as conn:
        conn.execute(
            "create table if not exists traffic(repo text primary key,version text,edges text)"
        )
        row = conn.execute(
            "select version, edges from traffic where repo=?", (g.id,)
        ).fetchone()
    if not row or row[0] != version(g):
        return None
    return [
        e
        for e in (Edge(**item) for item in json.loads(row[1]))
        if e.src in g.nodes and e.dst in g.nodes
    ]


def compare(g):
    row = recording(g)
    observed = row or []
    static = {
        (e.src, e.dst): e.id
        for e in g.edges
        if e.kind == "CALLS" and e.resolution != "unresolved"
    }
    runtime = {(e.src, e.dst): e.id for e in observed}
    return Traffic(
        observed=observed,
        dynamic=[runtime[k] for k in runtime.keys() - static.keys()],
        unobserved=[static[k] for k in static.keys() - runtime.keys()]
        if row is not None
        else [],
    )


def trace(args):
    root = Path.cwd()
    g = index(root)
    symbols = {}
    for n in g.nodes.values():
        if n.lang == "py" and n.kind in {"module", "method", "function"}:
            q = (
                "<module>"
                if n.kind == "module"
                else n.qualname.removeprefix(
                    n.path[:-3].replace("/", ".").removesuffix(".__init__") + "."
                )
            )
            symbols[(str(root / n.path), q)] = n.id
    counts = Counter()

    def identify(frame):
        code = frame.f_code
        return symbols.get(
            (code.co_filename, code.co_qualname.replace(".<locals>", ""))
        )

    def profile(frame, event, arg):
        if event == "call" and frame.f_back:
            dst = identify(frame)
            # A framework or library may stand between the two, as when it calls
            # a view or a signal handler, so look further up for this project.
            by = frame.f_back if dst else None
            for _ in range(60):
                if by is None:
                    break
                if src := identify(by):
                    if src != dst or by is frame.f_back:
                        counts[src, dst, by.f_lineno] += 1
                    break
                by = by.f_back

    if args[:1] == ["--"]:
        args = args[1:]
    if args and Path(args[0]).name in {"python", "python3"}:
        args = args[1:]
    if not args:
        raise SystemExit("Expected python script.py or pytest")
    saved = sys.argv, sys.path[:], sys.getprofile()
    sys.argv = args
    sys.path.insert(0, str(root))
    try:
        sys.setprofile(profile)
        if args[0] == "pytest":
            runpy.run_module("pytest", run_name="__main__")
        else:
            script = Path(args[0]).resolve()
            sys.path[0] = str(script.parent)
            runpy.run_path(str(script), run_name="__main__")
    finally:
        sys.setprofile(saved[2])
        sys.argv, sys.path = saved[:2]
        edges = []
        for (src, dst, line), count in counts.items():
            path = g.nodes[src].path
            lines = g.sources[path].splitlines()
            ev = Evidence(
                path=path,
                line=line,
                snippet=lines[line - 1].strip() if 0 < line <= len(lines) else "",
            )
            edges.append(
                Edge(
                    id=f"runtime:{src}:{dst}:{line}",
                    src=src,
                    dst=dst,
                    kind="RUNTIME_CALLS",
                    resolution="runtime",
                    confidence=1,
                    weight=count,
                    evidence=[ev],
                ).model_dump()
            )
        compare(g)
        with db() as conn:
            conn.execute(
                "insert or replace into traffic values(?,?,?)",
                (g.id, version(g), json.dumps(edges)),
            )
        print(f"Captured {sum(counts.values())} calls in {g.id}", file=sys.stderr)
