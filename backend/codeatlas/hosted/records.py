"""Who may see which project, kept in a database.

The maps themselves are large and stay in Vercel Blob. What is here has to be right at
once: a revoked member is out on the next request, and of two people who save the same
version only one can be first. A database promises that, and a listing of files does not.

DATABASE_URL names a Postgres database, or an SQLite file (sqlite:///path) for tests
and for trying the hosted copy on one computer.
"""

import os
import sqlite3
from contextlib import contextmanager
from threading import Lock

SCHEMA = """
create table if not exists people(
  id text primary key, login text not null, name text not null,
  picture text not null, seen bigint not null);
create table if not exists projects(
  id text primary key, name text not null, source text not null,
  maker text not null, made bigint not null);
create table if not exists versions(
  id text primary key,
  project text not null references projects(id) on delete cascade,
  number integer not null, name text not null, path text not null,
  base text not null, base_name text not null,
  author text not null, made bigint not null,
  unique(project, number));
create table if not exists members(
  project text not null references projects(id) on delete cascade,
  person text not null,
  role text not null check(role in ('owner','editor','viewer')),
  since bigint not null, primary key(project, person));
create table if not exists invitations(
  id text primary key,
  project text not null references projects(id) on delete cascade,
  secret text not null unique,
  role text not null check(role in ('editor','viewer')),
  maker text not null, made bigint not null, expires bigint not null,
  used_by text not null default '');
create table if not exists changes(
  version text not null references versions(id) on delete cascade,
  path text not null, added integer not null, removed integer not null,
  primary key(version, path));
create table if not exists claims(
  workspace text primary key, person text not null, made bigint not null);
create index if not exists members_person on members(person);
"""

ready = set()
preparing = Lock()
pools = {}


def address():
    return os.getenv("DATABASE_URL", "") or os.getenv("POSTGRES_URL", "")


class Clash(Exception):
    """Another request stored the same thing first."""


class Session:
    """Statements of one transaction, written with ? for each value."""

    def __init__(self, conn, postgres):
        self.conn, self.postgres = conn, postgres

    def run(self, sql, *values):
        if self.postgres:
            sql = sql.replace("?", "%s")
        return self.conn.execute(sql, values)

    def rows(self, sql, *values):
        cursor = self.run(sql, *values)
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def row(self, sql, *values):
        return next(iter(self.rows(sql, *values)), None)

    def hold(self, project):
        """Let nobody else change this project until the transaction ends."""
        return self.run("update projects set id=id where id=?", project).rowcount


@contextmanager
def records():
    """One transaction: all of it is stored, or none."""
    where = address()
    if where.startswith("sqlite:"):
        with sqlite_records(where.split("///", 1)[1]) as found:
            yield found
    else:
        with postgres_records(where) as found:
            yield found


@contextmanager
def sqlite_records(path):
    conn = sqlite3.connect(path, timeout=20, isolation_level=None)
    try:
        conn.execute("pragma foreign_keys=on")
        with preparing:
            if path not in ready:
                conn.executescript(SCHEMA)
                ready.add(path)
        conn.execute("begin immediate")
        try:
            yield Session(conn, False)
        except BaseException:
            conn.execute("rollback")
            raise
        conn.execute("commit")
    except sqlite3.IntegrityError as exc:
        raise Clash from exc
    finally:
        conn.close()


@contextmanager
def postgres_records(where):
    import psycopg
    from psycopg_pool import ConnectionPool

    with preparing:
        pool = pools.get(where)
        if pool is None:
            pool = pools[where] = ConnectionPool(
                where,
                min_size=0,
                max_size=4,
                timeout=15,
                max_idle=60,
                # The server may have slept, and the database closed the line meanwhile.
                check=ConnectionPool.check_connection,
                # Poolers in front of Postgres cannot keep prepared statements.
                kwargs={"prepare_threshold": None},
                open=True,
            )
        if where not in ready:
            with pool.connection() as conn:
                # Two new servers may start at once: one prepares, the other waits.
                conn.execute("select pg_advisory_xact_lock(727274)")
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        conn.execute(statement)
            ready.add(where)
    try:
        with pool.connection() as conn:
            yield Session(conn, True)
    except psycopg.IntegrityError as exc:
        raise Clash from exc
