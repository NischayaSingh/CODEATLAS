"""One test for each defect found in the end-to-end review of 25 December 2026."""

import io
import subprocess
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from codeatlas.analysis.history import snapshot
from codeatlas.analysis.intel import diff_nodes, directions, impact, revision_diff
from codeatlas.api import app
from codeatlas.assistant.copilot import validate
from codeatlas.indexing import ingest
from codeatlas.indexing.engine import index
from codeatlas.indexing.store import load, repos
from codeatlas.views.flow import cfg


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")

    def build(name, files):
        for path, text in files.items():
            file = tmp_path / name / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        return tmp_path / name

    return build


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def links(g, *kinds):
    return {
        (g.nodes[e.src].name, e.kind, g.nodes[e.dst].name)
        for e in g.edges
        if e.kind in kinds
    }


def named(g, name):
    return next(n.id for n in g.nodes.values() if n.name == name)


def finished(client, job):
    for _ in range(200):
        job = client.get("/jobs/" + job["id"]).json()
        if job["state"] in {"done", "failed"}:
            return job
        time.sleep(0.02)
    raise AssertionError("The job never ended")


def upload(client, files, name="shop.zip"):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for path, text in files.items():
            z.writestr(path, text)
    reply = client.post("/repos/upload", files={"file": (name, data.getvalue())})
    return finished(client, reply.json())


def test_zip_upload_when_git_ignores_the_data_folder(make, monkeypatch):
    # This is how `make dev` runs: .codeatlas sits in a repository ignoring it.
    host = make("host", {".gitignore": ".codeatlas/\n"})
    git(host, "init", "-q")
    monkeypatch.setenv("CODEATLAS_DATA", str(host / ".codeatlas"))
    client = TestClient(app)
    job = upload(client, {"app.py": "def main(): pass\n", "__MACOSX/._app.py": "\0"})
    assert job["message"] == "Indexed 1 files"
    assert repos() == [{"id": job["repo"], "name": "shop", "version_of": ""}]
    assert not load(job["repo"]).errors


def test_import_failures_end_and_explain_themselves(make, monkeypatch, tmp_path):
    client = TestClient(app)
    job = upload(client, {"index.rb": "x"})
    assert job["state"] == "failed" and "It has 1 Ruby file" in job["message"]
    assert repos() == []

    def submit(**body):
        return finished(client, client.post("/repos", json=body).json())

    assert "no folder at /missing" in submit(path="/missing")["message"]
    assert "HTTPS Git URL" in submit(path="git@github.com:a/b.git")["message"]
    root = make("shop", {"a.py": "x = 1\n"})
    assert submit(path=f" {root} ")["state"] == "done"

    def crash(_):
        raise KeyError("surprise")

    monkeypatch.setattr(ingest, "index", crash)
    assert "surprise" in submit(path=str(root))["message"]


def test_git_import_is_named_and_updated(make, monkeypatch):
    origin = make("origin", {"a.py": "def one(): pass\n"})
    git(origin, "init", "-q")
    git(origin, "add", ".")
    git(origin, "commit", "-qm", "1")
    run = subprocess.run

    def local(command, **options):
        # The real thing is limited to HTTPS. Swap in a local repository.
        command = [
            "protocol.file.allow=always"
            if x == "protocol.https.allow=always"
            else origin.as_uri()
            if x == "https://github.com/acme/shop"
            else x
            for x in command
        ]
        return run(command, **options)

    monkeypatch.setattr(ingest.subprocess, "run", local)
    page = "https://github.com/acme/shop/tree/main/src"
    root, note = ingest.checkout(page)
    assert root.name == "shop" and not note
    (origin / "a.py").write_text("def two(): pass\n")
    git(origin, "commit", "-qam", "2")
    assert ingest.checkout(page) == (root, "")
    assert "two" in (root / "a.py").read_text()
    # An edit made through the app is never thrown away.
    (root / "a.py").write_text("def mine(): pass\n")
    _, note = ingest.checkout(page)
    assert "edited" in note and "mine" in (root / "a.py").read_text()


def test_projects_with_the_same_folder_name_stay_apart(make):
    index(make("one/app", {"a.py": "x = 1\n"}))
    index(make("two/app", {"a.py": "x = 1\n"}))
    assert [r["name"] for r in repos()] == ["app (one)", "app (two)"]


def test_other_websites_cannot_use_the_workspace(make):
    g = index(make("shop", {"a.py": "x = 1\n"}))
    client = TestClient(app)
    ask = {"repo": g.id, "path": "a.py"}
    assert client.get("/source", params=ask).status_code == 200
    local = {"host": "127.0.0.1:5173", "origin": "http://127.0.0.1:5173"}
    assert client.get("/source", params=ask, headers=local).status_code == 200
    for headers in (
        {"host": "evil.example:8000"},
        {"origin": "https://evil.example"},
        {"origin": "null"},
    ):
        assert client.get("/source", params=ask, headers=headers).status_code == 403


def test_saving_a_deleted_file_is_a_conflict(make):
    root = make("shop", {"a.py": "x = 1\n", "b.py": "y = 1\n"})
    g = index(root)
    (root / "a.py").unlink()
    body = {"repo": g.id, "path": "a.py", "original": "x = 1\n", "text": ""}
    assert TestClient(app).put("/source", json=body).status_code == 409


def test_code_that_does_not_parse_is_not_saved(make):
    root = make("shop", {"a.py": "x = 1\n"})
    body = {
        "repo": index(root).id,
        "path": "a.py",
        "original": "x = 1\n",
        "text": "def broken(:\n",
    }
    reply = TestClient(app).put("/source", json=body)
    assert reply.status_code == 400 and "Not saved" in reply.json()["detail"]
    assert (root / "a.py").read_text() == "x = 1\n"
    # A file that was broken before can still be repaired in steps.
    (root / "a.py").write_text("def broken(:\n")
    body |= {"original": "def broken(:\n", "text": "def broken(\n"}
    assert TestClient(app).put("/source", json=body).status_code == 200


def test_sql_verbs(make):
    g = index(
        make(
            "shop",
            {
                "a.py": "def clear(c):\n    c.execute('DELETE FROM carts')\n"
                "def lock(c):\n    c.execute('SELECT * FROM stock FOR UPDATE NOWAIT')\n"
                "def put(c):\n    c.execute('INSERT INTO t VALUES (1) "
                "ON CONFLICT DO UPDATE SET a = 1')\n",
                "B.java": 'class B { void f() { run("DELETE FROM logs"); } }',
            },
        )
    )
    assert links(g, "READS", "WRITES") == {
        ("clear", "WRITES", "carts"),
        ("lock", "READS", "stock"),
        ("put", "WRITES", "t"),
        ("f", "WRITES", "LOGS"),
    }


def test_cics_files(make):
    lines = [
        "PROGRAM-ID. P.",
        "PROCEDURE DIVISION.",
        "MAIN.",
        "    EXEC CICS STARTBR DATASET('BROWSED') END-EXEC",
        "    EXEC CICS READ FILE('LOADED') END-EXEC",
        "    EXEC CICS REWRITE DATASET('SAVED') END-EXEC",
        "    GOBACK.",
    ]
    g = index(make("cics", {"P.cbl": "".join(f"       {x}\n" for x in lines)}))
    assert links(g, "READS", "WRITES") == {
        ("MAIN", "READS", "BROWSED"),
        ("MAIN", "READS", "LOADED"),
        ("MAIN", "WRITES", "SAVED"),
    }


def test_mock_patches_are_not_endpoints(make):
    g = index(
        make(
            "shop",
            {
                "test_a.py": "from unittest import mock\nfrom unittest.mock import patch\n"
                "@patch('shop.send')\ndef test_one(m): pass\n"
                "@mock.patch('shop.send')\ndef test_two(m): pass\n"
                "@app.patch('/items')\ndef change(): pass\n"
            },
        )
    )
    found = {n.name for n in g.nodes.values() if n.kind == "endpoint"}
    assert found == {"PATCH /items"}


def test_django_routes_reach_their_views(make):
    g = index(
        make(
            "shop",
            {
                "front/urls.py": "from django.urls import include, path\n"
                "from front import views\nfrom front.pages import Home\n"
                "urlpatterns = [\n    path('buy/', views.buy),\n"
                "    path('safe/', login_required(views.safe)),\n"
                "    path('', Home.as_view()),\n"
                "    path('api/', include('api.urls')),\n]\n",
                "front/views.py": "def buy(r): pass\ndef safe(r): pass\n",
                "front/pages.py": "class Home: pass\n",
            },
        )
    )
    assert links(g, "ROUTES_TO") == {
        ("ANY /buy/", "ROUTES_TO", "buy"),
        ("ANY /safe/", "ROUTES_TO", "safe"),
        ("ANY /", "ROUTES_TO", "Home"),
    }
    assert {e.resolution for e in g.edges if e.kind == "ROUTES_TO"} == {"exact"}


def test_return_type_edit_updates_calls(make):
    code = (
        "class A:\n    def go(self): pass\nclass B:\n    def go(self): pass\n"
        "def make() -> A: ...\ndef run():\n    make().go()\n"
    )
    root = make("shop", {"m.py": code})
    index(root)
    (root / "m.py").write_text(code.replace("-> A", "-> B"))
    assert index(root).edges == index(root, persist=False).edges


def test_undone_edit_replaces_a_graph_stored_elsewhere(make):
    from codeatlas.indexing import incremental

    root = make("shop", {"a.py": "def one(): pass\n"})
    index(root)
    mine = dict(incremental._recent)
    (root / "a.py").write_text("def two(): pass\n")
    index(root)
    # As another process would leave it: the stored graph is newer than ours.
    incremental._recent.update(mine)
    (root / "a.py").write_text("def one(): pass\n")
    g = index(root)
    assert "one" in {n.name for n in load(g.id).nodes.values()}


def test_diff_counts_removed_lines_where_they_were(make):
    code = "def first():\n    x = 1\n    return x\n\n\ndef second():\n    p = 1\n    q = 2\n    return p\n"
    root = make("shop", {"café.py": code})
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "1")
    (root / "café.py").write_text("\n" * 6 + code.replace("    q = 2\n", ""))
    git(root, "commit", "-qam", "2")
    g = index(root)
    found = {
        g.nodes[i].name for i in diff_nodes(g, revision_diff(root, "HEAD~1", "HEAD"))
    }
    assert "second" in found and "first" not in found
    assert next(n for n in g.nodes.values() if n.kind == "file").metrics.commits == 2


def test_snapshot_of_a_package_resolves_its_own_imports(make):
    root = make(
        "shop",
        {
            "__init__.py": "",
            "a.py": "def f(): pass\n",
            "b.py": "from shop.a import f\ndef g():\n    f()\n",
        },
    )
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "1")
    g = index(root)
    old = snapshot(root, g.id, git(root, "rev-parse", "HEAD"))
    assert links(old, "CALLS") == links(g, "CALLS") == {("g", "CALLS", "f")}


def test_impact_of_a_container_includes_its_contents(make):
    root = make(
        "shop",
        {
            "core.py": "class Till:\n    def pay(self): pass\n",
            "web.py": "from core import Till\ndef buy():\n    till = Till()\n    till.pay()\n",
        },
    )
    g = index(root)
    file = next(n for n in g.nodes.values() if n.kind == "file" and n.path == "core.py")
    for i in (file.id, named(g, "Till"), file.parent_id):
        report = impact(g, [i])
        assert report.changed == [i]
        assert named(g, "pay") not in {a.id for a in report.affected}
    assert named(g, "buy") in {a.id for a in impact(g, [file.id]).affected}


def test_route_says_write_when_code_reads_and_writes(make):
    code = "def f(c):\n    c.execute('INSERT INTO t VALUES (1)')\n    c.execute('SELECT * FROM t')\n"
    g = index(make("shop", {"a.py": code}))
    route = directions(g, named(g, "f"), named(g, "t"))[0]
    assert route.steps[-1].kind == "WRITES"


def test_statements_on_one_line_have_their_own_ids(make):
    java = (
        "class A {\n int f(int x) {\n  if (x > 1) return 5;\n"
        "  outer: for (;;) {\n   x++;\n  }\n  g();\n  return x;\n }\n}\n"
    )
    g = index(make("shop", {"A.java": java}))
    chart = cfg(g, named(g, "f"))
    ids = [s.id for s in chart.stops]
    assert len(ids) == len(set(ids))
    assert all(r.src != r.dst for r in chart.roads)
    assert {"for (;;)", "x++;", "g();"} <= {s.label for s in chart.stops}


def test_only_a_real_default_closes_a_switch(make):
    code = "def f(x):\n    match x:\n        case M.DEFAULT: a()\n    b()\n"
    g = index(make("shop", {"a.py": code}))
    chart = cfg(g, named(g, "f"))
    assert "otherwise" in {r.label for r in chart.roads}
    (index(make("tidy", {"a.py": code.replace("M.DEFAULT", "_")})))
    g = index(make("tidy", {}))
    assert "otherwise" not in {r.label for r in cfg(g, named(g, "f")).roads}


def test_citations_may_end_in_a_bracket(make):
    g = index(make("shop", {"a.py": "class Items(list[str]): pass\n"}))
    key = next(i for i in g.nodes if i.endswith("list[str]"))
    text = f"[[node:{key}]] is used."
    assert validate(g, text, {key}) == (text, [key], "grounded")


def test_search_puts_the_closest_name_first(make):
    files = {
        "notices.py": "def sendflappingnotices():\n    return 1\n",
        "tests/test_ping.py": "def test_ping():\n    assert True\n",
        "views.py": "def ping_details():\n    return 1\n\n\ndef ping():\n    return 1\n",
    }
    repo = index(make("shop", files)).id
    found = TestClient(app).get("/search", params={"repo": repo, "q": " Ping "})
    names = [n["name"] for n in found.json()]
    assert names[:2] == ["ping", "ping_details"]
    # A match inside a word, and a test, come after the code that is named for it.
    assert names.index("test_ping") < names.index("sendflappingnotices")
    assert names.index("ping_details") < names.index("test_ping")
