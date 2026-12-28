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
from time import monotonic

from ..models import Graph
from ..workspace_access import workspace_enabled
from .engine import VERSION, db, index
from .samples import newer_shop

workspace = ContextVar("workspace", default=None)
renewing = Lock()
renewed = set()
listed = {}
shelving = Lock()
shelf = OrderedDict()


def saved(age=0):
    """This visitor's stored projects, as (id, name, path).

    Vercel counts every listing, and closes the storage for 30 days once a free
    plan has used 2,000 in a month. So a listing up to `age` seconds old will do
    where a missing project leads to a new one anyway.
    """
    from vercel.blob.sync import query_blobs

    owner = workspace.get()
    when, rows = listed.get(owner, (0, []))
    if not when or monotonic() - when > age:
        rows = []
        for blob in query_blobs(prefix=owner + "/"):
            _, key, filename = blob.pathname.split("/")
            rows.append((key, filename.removesuffix(".gz"), blob.pathname))
        if len(listed) > 500:
            listed.clear()
        listed[owner] = monotonic(), rows
    return rows


def keep(path, graph):
    """Store a project's map in the private storage of the hosted version."""
    from vercel.blob.sync import put_blob

    data = gzip.compress(graph.model_dump_json().encode(), 6)
    put_blob(path, data, access="private", allow_overwrite=True)
    listed.pop(workspace.get(), None)


def snapshot(path):
    """A stored map. The last few stay in memory, up to what a small server has."""
    with shelving:
        if path in shelf:
            shelf.move_to_end(path)
            return shelf[path][0]
    graph, size = fetch(path)
    with shelving:
        shelf[path] = graph, size
        while len(shelf) > 1 and sum(s for _, s in shelf.values()) > 80_000_000:
            shelf.popitem(last=False)
    return graph


def fetch(path):
    from vercel.blob.sync import get_blob

    data = gzip.decompress(get_blob(path, access="private").body)
    graph = Graph.model_validate_json(data)
    # The guided edits are made for the shop as it is now.
    texts = newer_shop(graph)
    if texts or graph.version != VERSION:
        graph = renewal(path, graph, texts)
    return graph, len(data)


def renewal(path, graph, texts=None):
    fresh = reread(graph, texts)
    if fresh is not graph:
        try:
            keep(path, fresh)
        except Exception:  # it is only read again next time
            logging.exception("Could not store a project that was read again")
    return fresh


def reread(graph, texts=None):
    """Read a stored project again, from these texts or the sources kept with its map."""
    try:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            texts = texts or {**graph.sources, **graph.settings}
            for path, source in texts.items():
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(source, encoding="utf-8")
            fresh = index(root, persist=False)
    except Exception:  # the earlier map still works
        logging.exception("Could not read a stored project again")
        return graph
    fresh.id, fresh.name, fresh.skipped = graph.id, graph.name, graph.skipped
    fresh.origin, fresh.patch = graph.origin, graph.patch
    if graph.readme:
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
        for age in (600, 0):
            for repo, _, path in saved(age):
                if repo == key:
                    return snapshot(path)
        raise KeyError(key)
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
        named = [*distinct((name, key) for key, name, _ in saved())]
        made = versions()
        return [
            {"id": key, "name": name, "version_of": made.get(key, ("",))[0]}
            for name, key in named
        ]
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
