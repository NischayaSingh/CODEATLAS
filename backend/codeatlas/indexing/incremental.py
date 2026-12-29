"""Fast path for edits that preserve the reference graph and symbol identity."""

import hashlib
import json
import subprocess
from pathlib import Path
from threading import Lock
from time import perf_counter

from ..models import Graph
from .webtests import addresses

_guard = Lock()
_recent: dict[tuple[str, str], tuple[str, int, Graph]] = {}


def revision(root):
    if not (Path(root) / ".git").exists() and not any(
        (p / ".git").exists() for p in Path(root).parents
    ):
        return ""
    return subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        capture_output=True,
        check=False,
        text=True,
    ).stdout.strip()


def remember(key, commit, rowid, graph):
    with _guard:
        if len(_recent) >= 3 and key not in _recent:
            _recent.pop(next(iter(_recent)))
        _recent[key] = (commit, rowid, graph)


def signature(chunk):
    return (
        chunk["refs"],
        chunk["aliases"],
        chunk["types"],
        chunk["returns"],
        chunk["bases"],
        chunk["tables"],
        chunk.get("getters"),
        chunk.get("unfinished"),
        chunk.get("params"),
        chunk.get("calls"),
        chunk.get("stars"),
        chunk.get("offered"),
        [
            (n["id"], n["parent_id"], n["is_entry_point"], n["layer"])
            for n in chunk["nodes"]
        ],
    )


def fast_update(conn, key, commit, current, root, start, parse, cache_key):
    with _guard:
        previous = _recent.get(key)
    if not previous or previous[0] != commit:
        return None
    _, rowid, old = previous
    if old.errors or old.sources.keys() != current.sources.keys():
        return None
    if old.readme != current.readme or old.aside != current.aside:
        return None
    changed = [p for p, s in current.sources.items() if s != old.sources[p]]
    if len(changed) > 1:
        return None
    if not changed:
        # Another process may have stored a newer graph since this one.
        row = conn.execute("select rowid from repos where id=?", (old.id,)).fetchone()
        return old if row and row[0] == rowid else None
    path = changed[0]
    if not path.endswith(".py"):
        return None
    row = conn.execute(
        "select value from parsed where hash=?", (cache_key(path, old.sources[path]),)
    ).fetchone()
    if not row:
        return None
    before = json.loads(row[0])
    top = next(n for n in old.nodes.values() if n.path == path)
    if top.layer == "test" and addresses(old.sources[path]) != addresses(
        current.sources[path]
    ):
        # The test now calls other APIs.
        return None
    after, error = parse((path, current.sources[path]))
    if error or signature(before) != signature(after):
        return None
    # The underlying graph stays immutable for in-flight API readers.
    current.nodes = old.nodes.copy()
    current.edges = list(old.edges)
    changed_ids = set()
    changed_lines = current.sources[path].splitlines()
    for raw in after["nodes"]:
        n = old.nodes[raw["id"]]
        updated = n.model_copy(deep=True)
        updated.start_line = raw["start_line"]
        updated.end_line = raw["end_line"]
        updated.metrics.sloc = raw["metrics"]["sloc"]
        if updated.metrics.complexity != raw["metrics"]["complexity"]:
            return None
        current.nodes[n.id] = updated
        changed_ids.add(n.id)
    top = current.nodes[after["nodes"][0]["id"]]
    file = old.nodes[top.parent_id].model_copy(deep=True)
    delta = top.metrics.sloc - file.metrics.sloc
    file.metrics.sloc = top.metrics.sloc
    file.end_line = top.end_line
    current.nodes[file.id] = file
    for owner in (file.parent_id, file.domain_id):
        region = old.nodes[owner].model_copy(deep=True)
        region.metrics.sloc += delta
        current.nodes[owner] = region
    for index, e in enumerate(old.edges):
        if e.src not in changed_ids and e.dst not in changed_ids:
            continue
        updated = e.model_copy(deep=True)
        for ev in updated.evidence:
            if e.kind == "CONTAINS":
                ev.line = current.nodes[e.dst].start_line
            if ev.path == path:
                ev.snippet = (
                    changed_lines[ev.line - 1].strip()[:350]
                    if 0 < ev.line <= len(changed_lines)
                    else ""
                )
        current.edges[index] = updated
    conn.execute("begin immediate")
    version = conn.execute("select rowid from repos where id=?", (old.id,)).fetchone()
    if not version or version[0] != rowid:
        conn.rollback()
        return None
    conn.execute(
        "insert or replace into parsed values(?,?)",
        (cache_key(path, current.sources[path]), json.dumps(after)),
    )
    conn.execute(
        "update files set sha256=? where repo=? and path=?",
        (hashlib.sha256(current.sources[path].encode()).hexdigest(), old.id, path),
    )
    # Bundles are rebuilt on demand after an edit.
    conn.execute("delete from bundles where repo=?", (old.id,))
    current.timings = {"total": perf_counter() - start}
    cursor = conn.execute(
        "insert or replace into repos values(?,?,?)",
        (old.id, str(root), current.model_dump_json()),
    )
    conn.commit()
    remember(key, commit, cursor.lastrowid, current)
    return current
