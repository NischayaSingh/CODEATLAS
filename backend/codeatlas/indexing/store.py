import gzip
import logging
import re
import sqlite3
import tempfile
from collections import Counter, OrderedDict
from contextlib import closing
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from threading import Lock

from ..models import Graph
from ..workspace_access import workspace_enabled
from .engine import VERSION, db, index

# Who asks, in the hosted copy: an account, or "guest". Nothing on one's own computer.
workspace = ContextVar("workspace", default=None)
renewing = Lock()
renewed = set()
shelving = Lock()
shelf = OrderedDict()


def keep(path, graph, again=False):
    """Store a project's map in the private storage of the hosted version.

    A new map never replaces a stored one, unless it is the same project read again.
    """
    from vercel.blob.sync import put_blob

    data = gzip.compress(graph.model_dump_json().encode(), 6)
    put_blob(path, data, access="private", allow_overwrite=again)


def snapshot(path):
    """A stored map."""
    return shelved(path, lambda: fetch(path))


def shelved(path, make):
    """The last few maps stay in memory, up to what a small server has."""
    with shelving:
        if path in shelf:
            shelf.move_to_end(path)
            return shelf[path][0]
    graph, size = make()
    with shelving:
        shelf[path] = graph, size
        while len(shelf) > 1 and sum(s for _, s in shelf.values()) > 80_000_000:
            shelf.popitem(last=False)
    return graph


def fetch(path):
    from vercel.blob.sync import get_blob

    data = gzip.decompress(get_blob(path, access="private").body)
    graph = Graph.model_validate_json(data)
    return (graph if graph.version == VERSION else renewal(path, graph)), len(data)


def renewal(path, graph):
    fresh = reread(graph)
    if fresh is not graph:
        try:
            keep(path, fresh, again=True)
        except Exception:  # it is only read again next time
            logging.exception("Could not store a project that was read again")
    return fresh


def reread(graph):
    """Read a stored project again from the sources kept with its map."""
    try:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            for path, source in {**graph.sources, **graph.settings}.items():
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(source, encoding="utf-8")
            fresh = index(root, persist=False)
    except Exception:  # the earlier map still works
        logging.exception("Could not read a stored project again")
        return graph
    fresh.id, fresh.name, fresh.skipped = graph.id, graph.name, graph.skipped
    fresh.aside = graph.aside
    fresh.origin, fresh.patch = graph.origin, graph.patch
    fresh.readme, fresh.readme_path = graph.readme, graph.readme_path
    fresh.version_of = graph.version_of
    return fresh


@lru_cache(maxsize=6)
def decode(database, key, version):
    with closing(sqlite3.connect(database)) as conn:
        row = conn.execute(
            "select graph from repos where id=? and rowid=?", (key, version)
        ).fetchone()
    return Graph.model_validate_json(row[0]) if row else None


def load(key):
    if workspace.get():
        from ..hosted.projects import opened
        from .samples import SAMPLES
        from .samples import graph as sample

        # Asked every time, also for a map in memory: roles can be taken away.
        found = opened(key)
        return sample(key) if key in SAMPLES else snapshot(found.path)
    graph = stored(key)
    if graph.version != VERSION and workspace_enabled():
        with renewing:
            if key not in renewed:
                renewed.add(key)
                renew(key)
        return stored(key)
    return graph


def renew(key):
    """Read a project again once an update of this app sees more in the code."""
    root = root_for(key)
    if root.is_dir():
        try:
            index(root)
        except Exception:  # the earlier index still works
            logging.exception("Could not read %s again", root)


def stored(key):
    with closing(db()) as conn:
        database = conn.execute("pragma database_list").fetchone()[2]
        while True:
            row = conn.execute("select rowid from repos where id=?", (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            graph = decode(database, key, row[0])
            if graph is not None:
                return graph
            # A concurrent index replaced the row before it could be decoded.


def repos():
    from .versions import rows as versions

    if workspace.get():
        from ..hosted.projects import listing

        found = listing()
        names = distinct((r["name"], r["id"]) for r in found)
        return [{**r, "name": name} for r, (name, _) in zip(found, names)]
    made = versions()
    with db() as conn:
        rows = conn.execute("select id,root from repos order by root").fetchall()
    names = Counter(Path(root).name for _, root in rows)
    result = []
    for key, root in rows:
        path = Path(root)
        # Links and menus go by name, so two projects never share one. Downloads
        # and uploads sit in folders named by a hash, which would tell nobody much.
        name = made[key][1] if key in made else path.name
        if names[name] > 1 and not re.fullmatch(
            r"(git-)?[0-9a-f]{16,}", path.parent.name
        ):
            name = f"{name} ({path.parent.name})"
        result.append((name, key))
    return [
        {"id": key, "name": name, "version_of": made.get(key, ("",))[0]}
        for name, key in distinct(result)
    ]


def distinct(projects):
    """Give each (name, key) a name of its own, by numbering the repeats."""
    used = set()
    for base, key in projects:
        name, copy = base, 2
        while name in used:
            name, copy = f"{base} {copy}", copy + 1
        used.add(name)
        yield name, key


def roots():
    with db() as conn:
        return [Path(root) for (root,) in conn.execute("select root from repos")]


def forget(key):
    with db() as conn:
        conn.execute("delete from repos where id=?", (key,))
        for table in ("nodes", "edges", "files", "bundles"):
            conn.execute(f"delete from {table} where repo=?", (key,))
        # These are only there once somebody has used them.
        for table, column in (("versions", "id"), ("traces", "repo")):
            kept = "select 1 from sqlite_master where name=?"
            if conn.execute(kept, (table,)).fetchone():
                conn.execute(f"delete from {table} where {column}=?", (key,))


def root_for(key):
    if workspace.get():
        from fastapi import HTTPException

        raise HTTPException(400, "Git history requires a local checkout")
    with db() as conn:
        row = conn.execute("select root from repos where id=?", (key,)).fetchone()
    if not row:
        raise KeyError(key)
    return Path(row[0])
