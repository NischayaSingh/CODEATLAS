import hashlib
import json
import runpy
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from ..indexing.engine import db, index
from ..models import Edge, Evidence


class Session(BaseModel):
    """One run of a program that was watched."""

    at: str
    command: str
    calls: int  # links between two places, however often they were used
    kept: int  # those whose code has not changed since


class Traffic(BaseModel):
    observed: list[Edge]
    dynamic: list[str]
    unobserved: list[str]
    # Calls that the source names without saying what they lead to.
    unresolved: int = 0
    sessions: list[Session] = Field(default_factory=list)


# Runs that are remembered for a project. Older ones give way to new ones.
KEPT = 50


def mark(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def tables(conn):
    conn.execute(
        "create table if not exists traces(id integer primary key autoincrement,"
        "repo text,at text,command text,files text,edges text)"
    )


def sessions(g):
    """Every run that was watched, with the links in it that still hold.

    A link holds while the files at both of its ends are as they were. An edit
    elsewhere does not make what was seen untrue."""
    from ..indexing.store import workspace

    if workspace.get():
        return []
    with db() as conn:
        tables(conn)
        rows = conn.execute(
            "select at, command, files, edges from traces where repo=? order by id",
            (g.id,),
        ).fetchall()
    now = {path: mark(text) for path, text in g.sources.items()} if rows else {}
    found = []
    for at, command, files, edges in rows:
        files = json.loads(files)
        same = {path for path, was in files.items() if now.get(path) == was}
        edges = [Edge(**item) for item in json.loads(edges)]
        kept = [
            e
            for e in edges
            if e.src in g.nodes
            and e.dst in g.nodes
            and {g.nodes[e.src].path, g.nodes[e.dst].path} <= same
        ]
        said = Session(at=at, command=command, calls=len(edges), kept=len(kept))
        # A run that saw nothing says something as long as its code is the same.
        found.append((said, kept, len(same) == len(files)))
    return found


def recording(g):
    """Calls seen in any run of the code as it is now, or None if there was none."""
    found = sessions(g)
    if not any(kept or current for _, kept, current in found):
        return None
    joined = {}
    for _, kept, _ in found:
        for e in kept:
            if e.id in joined:
                joined[e.id].weight += e.weight
            else:
                joined[e.id] = e
    return list(joined.values())


def remember(g, command, edges):
    """Adds a run to those of this project."""
    paths = {g.nodes[i].path for e in edges for i in (e.src, e.dst)}
    files = {p: mark(g.sources[p]) for p in sorted(paths or g.sources)}
    with db() as conn:
        tables(conn)
        conn.execute(
            "insert into traces(repo,at,command,files,edges) values(?,?,?,?,?)",
            (
                g.id,
                datetime.now(UTC).isoformat(timespec="seconds"),
                command,
                json.dumps(files),
                json.dumps([e.model_dump() for e in edges]),
            ),
        )
        conn.execute(
            "delete from traces where repo=? and id not in "
            "(select id from traces where repo=? order by id desc limit ?)",
            (g.id, g.id, KEPT),
        )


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
        unresolved=sum(
            e.kind == "CALLS" and e.resolution == "unresolved" for e in g.edges
        ),
        sessions=[said for said, _, _ in sessions(g)][::-1],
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
                )
            )
        remember(g, " ".join(args)[:200], edges)
        print(f"Captured {sum(counts.values())} calls in {g.id}", file=sys.stderr)
