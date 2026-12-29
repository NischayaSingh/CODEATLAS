"""What SQLAlchemy writes for some statements, URLs and names, as JSON.

The only database is one of SQLite in memory.
"""

import json

import sqlalchemy as sa
from sqlalchemy import util
from sqlalchemy.dialects import mysql, postgresql, sqlite
from sqlalchemy.engine import default
from sqlalchemy.engine.url import make_url
from sqlalchemy.schema import CreateIndex, CreateTable

DIALECTS = {
    "plain": default.DefaultDialect(),
    "sqlite": sqlite.dialect(),
    "postgresql": postgresql.dialect(),
    "mysql": mysql.dialect(),
}


def outcome(call, *given, **more):
    try:
        said = call(*given, **more)
        return said if isinstance(said, str) else repr(said)
    except Exception as exc:  # noqa: BLE001 - a crash is an outcome too
        return f"{type(exc).__name__}: {str(exc)[:300]}"


def over(call, given):
    return {repr(g): outcome(call, g) for g in given}


def for_all(statements):
    return {
        f"{what}, {name}": outcome(lambda: str(s.compile(dialect=d)))
        for what, s in statements.items()
        for name, d in DIALECTS.items()
    }


T = sa.Table(
    "things",
    sa.MetaData(),
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String(20)),
)
engine = sa.create_engine("sqlite://", poolclass=sa.StaticPool)
T.metadata.create_all(engine)
with engine.begin() as db:
    db.execute(T.insert(), [{"id": i, "name": n} for i, n in enumerate("abc", 1)])


def rows(where):
    with engine.connect() as db:
        return [r.id for r in db.execute(sa.select(T).where(where).order_by(T.c.id))]


def chosen(among):
    """The rows that SQLite finds for some lists of IDs."""
    return {f"{ids} in SQLite": outcome(rows, among(ids)) for ids in IDS}


def filled(among):
    """What is sent to each kind of database for them."""
    return {
        f"{ids}, {name}": outcome(
            lambda: str(
                among(ids).compile(
                    dialect=d, compile_kwargs={"render_postcompile": True}
                )
            )
        )
        for ids in IDS
        for name, d in DIALECTS.items()
    }


def table(name, column="id"):
    return sa.Table(name, sa.MetaData(), sa.Column(column, sa.Integer))


def index(columns, name=None):
    """An index whose name is made up from the names of what it covers, if not given."""
    made = sa.MetaData(naming_convention={"ix": "ix_%(column_0_label)s"})
    t = sa.Table("t", made, sa.Column(columns, sa.Integer))
    return CreateIndex(sa.Index(name, t.c[columns]))


IDS = [], [1], [1, 2], [9]
URLS = [
    "sqlite://",
    "postgresql://host/db",
    "postgresql://ada@host/db",
    "postgresql://ada:@host/db",
    "postgresql://ada:pw@host:5432/db",
    "postgresql://ada:p%40w@host/db?b=2&a=1&a=3",
    "postgresql://ada:pw@[::1]:5432/db",
    "postgresql://[2001:db8::1]/db",
    "postgresql://10.0.0.1/db?x=",
    "mysql+pymysql:///db",
    "no url",
]
WORDS = ["true", " true ", "ON\n", "off", " 0", "t", "maybe", "", True, 0, None, 3]
found = {
    "make_url": over(
        lambda u: tuple(make_url(u)) and [*map(str, tuple(make_url(u)))], URLS
    ),
    "render_as_string": {
        f"{u}, {more}": outcome(lambda: make_url(u).render_as_string(**more))
        for u in URLS
        for more in ({}, {"hide_password": False})
    },
    "asbool": over(util.asbool, WORDS),
    "bool_or_str": over(util.bool_or_str("debug"), [*WORDS, "debug", " debug"]),
    "limit_clause": for_all(
        {
            "no limit": sa.select(T),
            "limit 2": sa.select(T).limit(2),
            "offset 1": sa.select(T).offset(1),
            "limit 2 offset 1": sa.select(T).limit(2).offset(1),
            "limit 0": sa.select(T).limit(0),
        }
    ),
    "in_": {**chosen(T.c.id.in_), **filled(T.c.id.in_)},
    "not_in": {**chosen(T.c.id.not_in), **filled(T.c.id.not_in)},
    "format_table": {
        f"{name}, {d}": outcome(
            DIALECTS[d].identifier_preparer.format_table, table(name)
        )
        for name in ("things", "Things", "THINGS", "select", "a b", "_x", "1x", "$x")
        for d in DIALECTS
    },
    "CreateTable": for_all(
        {
            "plain names": CreateTable(table("things")),
            "Mixed table": CreateTable(table("Things")),
            "mixed column": CreateTable(table("things", "theId")),
            "reserved column": CreateTable(table("things", "order")),
        }
    ),
    "CreateIndex": for_all(
        {
            "short made-up name": index("abc"),
            # ix_t_ is 5 letters long. PostgreSQL takes 63, MySQL 64 and others 9999.
            "made-up name of 62": index("c" * 57),
            "made-up name of 63": index("c" * 58),
            "made-up name of 64": index("c" * 59),
            "made-up name of 65": index("c" * 60),
            "given name": index("abc", "by_abc"),
            "given name, Mixed": index("abc", "byAbc"),
            "given name of 70": index("abc", "n" * 70),
        }
    ),
}
print(json.dumps(found))
