from functools import lru_cache
from pathlib import Path

from .engine import db
from .models import Graph


@lru_cache(maxsize=6)
def decode(key, version):
    with db() as conn:
        row = conn.execute("select graph from repos where id=?", (key,)).fetchone()
    if row is None:
        raise KeyError(key)
    return Graph.model_validate_json(row[0])


def load(key):
    with db() as conn:
        row = conn.execute("select rowid from repos where id=?", (key,)).fetchone()
    if row is None:
        raise KeyError(key)
    return decode(key, row[0])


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
