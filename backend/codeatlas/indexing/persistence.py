"""Relational lookup tables and level-of-detail bundles, replaced in one transaction."""

import hashlib
import sqlite3
from typing import Protocol

from ..models import Graph
from ..views.atlas import aggregate


class GraphStore(Protocol):
    def save(self, conn: sqlite3.Connection, graph: Graph) -> None: ...


class SQLiteStore:
    def save(self, conn, g):
        statements = [
            "create table if not exists nodes(repo text,id text,path text,parent_id text,primary key(repo,id))",
            "create table if not exists edges(repo text,id text,src text,dst text,kind text,primary key(repo,id))",
            "create table if not exists files(repo text,path text,sha256 text,primary key(repo,path))",
            "create table if not exists bundles(repo text,level integer,data text,primary key(repo,level))",
            "create index if not exists nodes_path on nodes(repo,path)",
            "create index if not exists nodes_parent on nodes(repo,parent_id)",
            "create index if not exists edges_src on edges(repo,src)",
            "create index if not exists edges_dst on edges(repo,dst)",
            "create index if not exists edges_kind on edges(repo,kind)",
        ]
        for statement in statements:
            conn.execute(statement)
        for table in ("nodes", "edges", "files", "bundles"):
            conn.execute(f"delete from {table} where repo=?", (g.id,))
        conn.executemany(
            "insert into nodes values(?,?,?,?)",
            ((g.id, n.id, n.path, n.parent_id) for n in g.nodes.values()),
        )
        conn.executemany(
            "insert into edges values(?,?,?,?,?)",
            ((g.id, e.id, e.src, e.dst, e.kind) for e in g.edges),
        )
        conn.executemany(
            "insert into files values(?,?,?)",
            (
                (g.id, p, hashlib.sha256(s.encode()).hexdigest())
                for p, s in g.sources.items()
            ),
        )
        conn.executemany(
            "insert into bundles values(?,?,?)",
            ((g.id, i, aggregate(g, i).model_dump_json()) for i in range(4)),
        )
