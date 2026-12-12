import sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from ..models import Graph
from .engine import db


@lru_cache(maxsize=6)
def decode(database, key, version):
    with closing(sqlite3.connect(database)) as conn:
        row = conn.execute(
            "select graph from repos where id=? and rowid=?", (key, version)
        ).fetchone()
    return Graph.model_validate_json(row[0]) if row else None


def load(key):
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
    with db() as conn:
        return [
            {"id": key, "name": Path(root).name}
            for key, root in conn.execute("select id,root from repos order by root")
        ]


def root_for(key):
    with db() as conn:
        row = conn.execute("select root from repos where id=?", (key,)).fetchone()
    if not row:
        raise KeyError(key)
    return Path(row[0])
