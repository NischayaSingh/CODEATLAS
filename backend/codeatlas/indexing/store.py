import logging
import re
import sqlite3
from collections import Counter
from contextlib import closing
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from threading import Lock

from ..models import Graph
from ..workspace_access import workspace_enabled
from .engine import VERSION, db, index

workspace = ContextVar("workspace", default=None)
renewing = Lock()
renewed = set()


def saved():
    from vercel.blob.sync import query_blobs

    for blob in query_blobs(prefix=workspace.get() + "/"):
        _, key, filename = blob.pathname.split("/")
        yield key, filename.removesuffix(".gz"), blob.pathname


@lru_cache(maxsize=6)
def snapshot(path):
    import gzip

    from vercel.blob.sync import get_blob

    return Graph.model_validate_json(
        gzip.decompress(get_blob(path, access="private").body)
    )


@lru_cache(maxsize=6)
def decode(database, key, version):
    with closing(sqlite3.connect(database)) as conn:
        row = conn.execute(
            "select graph from repos where id=? and rowid=?", (key, version)
        ).fetchone()
    return Graph.model_validate_json(row[0]) if row else None


def load(key):
    if workspace.get():
        for repo, _, path in saved():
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
    if workspace.get():
        return [{"id": key, "name": name} for key, name, _ in saved()]
    with db() as conn:
        rows = conn.execute("select id,root from repos order by root").fetchall()
    names = Counter(Path(root).name for _, root in rows)
    result = []
    used = set()
    for key, root in rows:
        path = Path(root)
        # Links and menus go by name, so two projects never share one. Downloads
        # and uploads sit in folders named by a hash, which would tell nobody much.
        name = path.name
        if names[name] > 1 and not re.fullmatch(
            r"(git-)?[0-9a-f]{16,}", path.parent.name
        ):
            name = f"{name} ({path.parent.name})"
        base, copy = name, 2
        while name in used:
            name, copy = f"{base} {copy}", copy + 1
        used.add(name)
        result.append({"id": key, "name": name})
    return result


def forget(key):
    with db() as conn:
        conn.execute("delete from repos where id=?", (key,))
        for table in ("nodes", "edges", "files", "bundles"):
            conn.execute(f"delete from {table} where repo=?", (key,))


def root_for(key):
    if workspace.get():
        from fastapi import HTTPException

        raise HTTPException(400, "Git history requires a local checkout")
    with db() as conn:
        row = conn.execute("select root from repos where id=?", (key,)).fetchone()
    if not row:
        raise KeyError(key)
    return Path(row[0])
