"""What a change does to the API, to stored data and to what protects the project, and how
sure the report is of it."""

import json
import subprocess

import pytest

from codeatlas.analysis.contract import api, data
from codeatlas.analysis.drift import NAME, approve, drift, told
from codeatlas.analysis.guardian import compare
from codeatlas.analysis.meaning import compare as differ
from codeatlas.analysis.report import build
from codeatlas.indexing.engine import index
from codeatlas.live.traffic import recording, remember
from codeatlas.models import Edge

APP = """from fastapi import Depends, FastAPI
from pydantic import BaseModel

app = FastAPI()


class Order(BaseModel):
    name: str
    amount: int
    note: str = ""


def login_required():
    pass


@app.post("/orders")
def create_order(order: Order, user=Depends(login_required)) -> Order:
    if order.amount > 40:
        raise ValueError("Too many")
    try:
        return save(order)
    except OSError:
        return order


@app.get("/orders")
def list_orders(page: int = 1):
    return []


def save(order):
    return order
"""


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))


def read(tmp_path, name, text, file="app.py"):
    root = tmp_path / name / "shop"
    root.mkdir(parents=True)
    (root / file).write_text(text)
    return index(root, persist=False)


def edited(tmp_path, *swaps):
    text = APP
    for old, new in swaps:
        assert old in text
        text = text.replace(old, new, 1)
    return read(tmp_path, "old", APP), read(tmp_path, "new", text)


def said(old, new, name="create_order"):
    a, b = (next(n for n in g.nodes.values() if n.name == name) for g in (old, new))
    a = next(n for n in old.nodes.values() if n.name == name and n.kind == "function")
    b = next(n for n in new.nodes.values() if n.name == name and n.kind == "function")
    return {(x.kind, x.text) for x in differ(old, new, a, b, {})}


def test_a_changed_check_is_named(tmp_path):
    found = said(*edited(tmp_path, ("order.amount > 40", "order.amount > 400")))
    assert (
        "checks",
        "Refused when order.amount > 40, and now when order.amount > 400",
    ) in found


def test_a_lost_permission_is_named(tmp_path):
    found = said(*edited(tmp_path, (", user=Depends(login_required)", "")))
    assert any(k == "access" and "login_required" in t for k, t in found)


def test_errors_that_are_no_longer_handled_or_are_hidden(tmp_path):
    lost = said(
        *edited(
            tmp_path,
            (
                "    try:\n        return save(order)\n    except OSError:\n"
                "        return order\n",
                "    return save(order)\n",
            ),
        )
    )
    assert ("handling", "No longer handles OSError") in lost
    hidden = said(
        *edited(
            tmp_path / "b",
            ("except OSError:\n        return order", "except OSError:\n        pass"),
        )
    )
    assert any(k == "handling" and "hides OSError" in t for k, t in hidden)


def test_other_edits_say_nothing_about_protection(tmp_path):
    found = said(
        *edited(tmp_path, ("return save(order)", "return save(order) or order"))
    )
    assert not {k for k, _ in found} & {"access", "checks", "handling"}


def test_what_callers_of_the_api_will_notice(tmp_path):
    old, new = edited(
        tmp_path,
        ("    amount: int\n", "    amount: float\n    phone: str\n"),
        ('"/orders")\ndef list_orders', '"/all-orders")\ndef list_orders'),
        ("def save(order):", '@app.get("/health")\ndef health():\n    return 1\n\n\n'
         "def save(order):"),
    )  # fmt: skip
    found = {p.text: p.kind for p in api(old, new)}
    assert found["POST /orders: Order now needs phone"] == "breaking"
    assert found["POST /orders: amount of Order is float, not int"] == "breaking"
    assert found["GET /orders is now GET /all-orders"] == "breaking"
    assert found["GET /health is new"] == "added"
    # The same code promises the same.
    assert api(old, old) == []


def test_an_optional_field_breaks_nobody(tmp_path):
    old, new = edited(
        tmp_path, ('    note: str = ""\n', '    note: str = ""\n    tip: int = 0\n')
    )
    assert {p.kind for p in api(old, new)} == {"added"}


def patch(path, *rows):
    body = "\n".join("+" + r for r in rows)
    return f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(rows)} @@\n{body}\n"


def test_migrations_say_what_happens_to_the_data(tmp_path):
    g = read(
        tmp_path,
        "db",
        'import sqlite3\n\n\ndef save_order(db):\n    db.execute("INSERT INTO orders '
        'VALUES (1)")\n',
    )
    sql = patch(
        "db/002.sql",
        "ALTER TABLE orders DROP COLUMN note;",
        "ALTER TABLE orders ADD COLUMN phone TEXT NOT NULL;",
        "ALTER TABLE orders ADD COLUMN tip INT NOT NULL DEFAULT 0;",
        "DROP TABLE carts;",
    )
    found = [(p.kind, p.text, p.line) for p in data(g, sql)]
    assert ("breaking", "Removes note from orders. Used by save_order", 1) in found
    assert any(k == "breaking" and "phone" in t and n == 2 for k, t, n in found)
    assert ("added", "Adds tip to orders", 3) in found
    assert ("breaking", "Removes the table carts", 4) in found


def test_migrations_written_in_python(tmp_path):
    g = read(tmp_path, "db", "x = 1\n")
    django = patch(
        "shop/migrations/0004_note.py",
        "operations = [",
        '    migrations.RemoveField(model_name="order", name="note"),',
        '    migrations.AddField(model_name="order", name="tip",',
        "        field=models.IntegerField(default=0)),",
        "]",
    )
    assert [(p.kind, p.text) for p in data(g, django)] == [
        ("breaking", "Removes note from order"),
        ("added", "Adds tip to order"),
    ]
    alembic = patch(
        "alembic/versions/3_x.py",
        "def upgrade():",
        '    op.drop_column("orders", "note")',
        "def downgrade():",
        '    op.drop_table("orders")',
    )
    assert [p.text for p in data(g, alembic)] == ["Removes note from orders"]
    # Only migrations are read this way, not every file that mentions a table.
    assert data(g, patch("notes.py", 'x = "DROP TABLE orders"')) == []


def test_the_report_of_two_revisions_has_it_all(tmp_path):
    root = tmp_path / "shop"
    root.mkdir()

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=root,
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    (root / "app.py").write_text(APP)
    git("add", ".")
    git("commit", "-qm", "one")
    (root / "app.py").write_text(APP.replace("    amount: int\n", ""))
    (root / "migrations").mkdir()
    (root / "migrations" / "2.sql").write_text("DROP TABLE orders;\n")
    git("add", ".")
    git("commit", "-qm", "two")
    report, _ = compare(root, "HEAD~1", "HEAD")
    assert [p.text for p in report.design.data] == ["Removes the table orders"]
    assert any("no longer has amount" in p.text for p in report.design.api)
    assert "### Changes to the API" in report.markdown
    assert not report.design.guards
    assert "not the chance of a failure" in report.markdown
    assert any(
        "stored data" in r.text and r.about == "chance" for r in report.impact.reasons
    )
    assert (report.impact.risk, report.impact.level) == (100, "High")


def test_the_evidence_is_graded_apart_from_the_risk(tmp_path):
    sure = read(
        tmp_path, "sure", "def a():\n    return 1\n\n\ndef b():\n    return a()\n"
    )
    key = next(n.id for n in sure.nodes.values() if n.name == "a")
    found = build(sure, [key]).basis
    assert (found.level, found.links, found.read) == ("Strong", 1, 1)
    assert "real projects" in found.limits and "Python" in found.limits
    lost = read(
        tmp_path,
        "lost",
        "def a(x):\n    x.go()\n    x.run()\n    return x.stop()\n",
    )
    key = next(n.id for n in lost.nodes.values() if n.name == "a")
    found = build(lost, [key]).basis
    assert found.unresolved and found.level != "Strong"


def test_runs_add_up_and_outlive_edits_elsewhere(tmp_path):
    root = tmp_path / "runs"
    root.mkdir()
    (root / "a.py").write_text("def a():\n    return 1\n")
    (root / "b.py").write_text("import a\n\n\ndef b(f):\n    return f()\n")
    (root / "c.py").write_text("x = 1\n")
    g = index(root)
    ids = {n.name: n.id for n in g.nodes.values() if n.kind == "function"}
    assert recording(g) is None

    def seen(src, dst, many):
        return Edge(
            id=f"runtime:{src}:{dst}:4",
            src=ids[src],
            dst=ids[dst],
            kind="RUNTIME_CALLS",
            resolution="runtime",
            confidence=1,
            weight=many,
            evidence=[{"path": "b.py", "line": 4, "snippet": "return f()"}],
        )

    remember(g, "first.py", [seen("b", "a", 2)])
    remember(g, "second.py", [seen("b", "a", 3)])
    assert [e.weight for e in recording(g)] == [5]
    (root / "c.py").write_text("x = 2\n")
    assert [e.weight for e in recording(index(root))] == [5]
    (root / "b.py").write_text("import a\n\n\ndef b(f):\n    return f() + 1\n")
    assert recording(index(root)) is None


def test_the_agreed_structure_and_what_is_new_since(tmp_path):
    root = tmp_path / "layers"
    for name in ("web", "store"):
        (root / name).mkdir(parents=True)
        (root / name / "__init__.py").write_text("")
    (root / "store" / "db.py").write_text("def load():\n    return 1\n")
    (root / "web" / "page.py").write_text(
        "from store.db import load\n\n\ndef show():\n    return load()\n"
    )
    assert drift(root) is None
    approve(root)
    assert json.loads((root / NAME).read_text())["accepted"]
    same = drift(root)
    assert not same.new and same.known and "Nothing new" in told(same)
    (root / "store" / "db.py").write_text(
        "def load():\n    from web.page import show\n\n    return show\n"
    )
    later = drift(root)
    assert {f.kind for f in later.new} >= {"cycle", "link"}
    assert all(f.path and f.line for f in later.new)
    # Agreeing again is a decision, and then it is known.
    approve(root)
    assert not drift(root).new


def test_the_report_names_a_check_that_differs(tmp_path):
    old, new = edited(tmp_path, ("order.amount > 40", "order.amount > 400"))
    from codeatlas.analysis.guardian import structure

    found = structure(old, new, "")[0].guards
    assert [p.kind for p in found] == ["checks"]
    assert found[0].text.startswith("create_order: refused when order.amount > 40")
    assert structure(old, old, "")[0].guards == []


def test_uncommitted_work_is_compared_in_the_same_way(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from codeatlas.api import app

    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    root = tmp_path / "shop"
    root.mkdir()
    (root / "app.py").write_text(APP)
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "one"],
    ):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    (root / "app.py").write_text(APP.replace("order.amount > 40", "order.amount > 9"))
    (root / "migrations").mkdir()
    (root / "migrations" / "2.sql").write_text("DROP TABLE orders;\n")
    g = index(root)
    client = TestClient(app)
    asked = {"repo": g.id, "base": "HEAD", "head": "WORKING"}
    found = client.post("/report", json=asked)
    if found.status_code == 400:
        from codeatlas.analysis.intel import WORKING

        found = client.post("/report", json={**asked, "head": WORKING})
    design = found.json()["design"]
    assert [p["kind"] for p in design["guards"]] == ["checks"]
    assert [p["text"] for p in design["data"]] == ["Removes the table orders"]
    # A pasted diff has no old version, but its migration can still be read.
    pasted = patch("migrations/3.sql", "ALTER TABLE orders DROP COLUMN note;")
    pasted += "--- a/app.py\n+++ b/app.py\n@@ -21 +21 @@\n-    x\n+    y\n"
    design = client.post("/report", json={"repo": g.id, "diff": pasted}).json()[
        "design"
    ]
    assert [p["text"] for p in design["data"]] == ["Removes note from orders"]
