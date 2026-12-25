import sqlite3
from contextlib import closing
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from ..models import Graph
from .engine import db

workspace = ContextVar("workspace", default=None)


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
        return [
            {"id": key, "name": Path(root).name}
            for key, root in conn.execute("select id,root from repos order by root")
        ]


def root_for(key):
    if workspace.get():
        from fastapi import HTTPException

        raise HTTPException(400, "Git history requires a local checkout")
    with db() as conn:
        row = conn.execute("select root from repos where id=?", (key,)).fetchone()
    if not row:
        raise KeyError(key)
    return Path(row[0])
