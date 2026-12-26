"""What a change report says about diffs that move, delete or resemble other files."""

import subprocess

import pytest
from fastapi.testclient import TestClient

from codeatlas.analysis.guardian import compare
from codeatlas.analysis.intel import read_diff
from codeatlas.analysis.report import build
from codeatlas.api import app
from codeatlas.indexing.engine import index

RULES = """def check_total(total):
    if total <= 0:
        raise ValueError("Total must be positive")
    return total
"""
API = """from fastapi import FastAPI
from shop.rules import check_total

app = FastAPI()


@app.post(
    "/orders",
    status_code=200,
)
def create(total):
    return check_total(total)


@app.get("/orders")
def listing():
    return []
"""


def make(root, files):
    for path, source in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source)
    return root


def named(g, name):
    return next(n.id for n in g.nodes.values() if n.name == name)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    return TestClient(app)


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def project(tmp_path, files):
    root = make(tmp_path / "work", files)
    git(root, "init", "-q")
    commit(root)
    return root


def commit(root):
    git(root, "add", "-A")
    git(root, "commit", "-qm", "step")


def names(g, ids):
    return {g.nodes[i].name for i in ids}


@pytest.mark.parametrize("target", [None, "shop/checks.py"])
def test_taking_away_a_file_that_is_still_used_is_high_risk(client, tmp_path, target):
    root = project(tmp_path, {"shop/rules.py": RULES, "shop/api.py": API})
    g = index(root)
    if target:
        git(root, "mv", "shop/rules.py", target)
    else:
        git(root, "rm", "-q", "shop/rules.py")
    diff = git(root, "diff", "HEAD")
    said = f"It {'moves' if target else 'deletes'} shop/rules.py, which shop/api.py"

    def check(body):
        report = client.post("/report", json={"repo": g.id, **body}).json()
        assert report["impact"]["level"] == "High", body
        assert report["impact"]["reasons"][0]["text"].startswith(said)
        assert "create" in [s["name"] for s in report["changed"]]
        assert "Update the code" in report["advice"]

    # Pasted before the project is read again, after it, and between two commits.
    check({"diff": diff})
    index(root)
    check({"diff": diff})
    check({"base": "HEAD", "head": "working copy"})
    commit(root)
    check({"base": "HEAD~1", "head": "HEAD"})


def test_a_move_that_updates_its_users_breaks_nothing(client, tmp_path):
    root = project(tmp_path, {"shop/rules.py": RULES, "shop/api.py": API})
    g = index(root)
    git(root, "mv", "shop/rules.py", "shop/checks.py")
    api = root / "shop/api.py"
    api.write_text(API.replace("shop.rules", "shop.checks"))
    diff = git(root, "diff", "HEAD")
    for graph in (g, index(root)):
        reading = read_diff(graph, diff)
        assert not reading.broken and reading.unused == ["shop/rules.py"]


def test_a_module_that_becomes_a_package_is_still_found(client, tmp_path):
    root = project(tmp_path, {"shop/rules.py": RULES, "shop/api.py": API})
    (root / "shop/rules").mkdir()
    git(root, "mv", "shop/rules.py", "shop/rules/__init__.py")
    assert not read_diff(index(root), git(root, "diff", "HEAD")).broken


def test_removing_a_function_that_is_still_imported(client, tmp_path):
    root = project(tmp_path, {"shop/rules.py": RULES, "shop/api.py": API})
    (root / "shop/rules.py").write_text("LIMIT = 5\n")
    reading = read_diff(index(root), git(root, "diff"))
    assert reading.broken == [
        "It takes check_total out of shop/rules.py, which shop/api.py still imports"
    ]


def test_a_file_with_the_same_name_elsewhere_is_not_confused(client, tmp_path):
    root = project(
        tmp_path,
        {
            "config.py": "def limit():\n    return 1\n\n\ndef rate(x):\n    return x * 2\n",
            "legacy/config.py": "def old(x):\n    return x + 100\n",
            "shop/config.py": "def b():\n    return 1\n",
        },
    )
    g = index(root)
    config = root / "config.py"
    config.write_text(config.read_text().replace("x * 2", "x * 9"))
    git(root, "rm", "-q", "legacy/config.py")
    g = index(root)
    assert names(g, read_diff(g, git(root, "diff", "HEAD")).ids) == {"rate"}
    commit(root)
    (root / "blog").mkdir()
    (root / "blog/config.py").write_text("def slug(x):\n    return x.lower()\n")
    git(root, "add", "-A")
    reading = read_diff(g, git(root, "diff", "HEAD"))
    assert not reading.ids and reading.unknown == ["blog/config.py"]
    commit(root)
    (root / "shop/config.py").write_text("def b():\n    return 2\n")
    higher = git(root, "diff").replace("shop/config.py", "services/kit/shop/config.py")
    assert names(g, read_diff(g, higher).ids) == {"b"}


def test_names_git_has_to_quote(client, tmp_path):
    root = project(tmp_path, {"café.py": "def brew(x):\n    return x * 2\n"})
    g = index(root)
    (root / "café.py").write_text("def brew(x):\n    return x * 3\n")
    diff = git(root, "-c", "core.quotepath=on", "diff")
    assert "\\303" in diff
    assert names(g, read_diff(g, diff).ids) == {"brew"}


def test_files_git_does_not_follow_yet_count_as_changes(client, tmp_path):
    root = project(tmp_path, {"app.py": "def go():\n    return 1\n"})
    (root / "new.py").write_text("def fresh():\n    return go()\n")
    g = index(root)
    body = {"repo": g.id, "base": "HEAD", "head": "working copy"}
    report = client.post("/report", json=body).json()
    assert [s["name"] for s in report["changed"]] == ["fresh"]


def test_one_line_of_a_long_decorator_belongs_to_its_function(client, tmp_path):
    root = project(tmp_path, {"shop/rules.py": RULES, "shop/api.py": API})
    api = root / "shop/api.py"
    api.write_text(API.replace("status_code=200", "status_code=201"))
    g = index(root)
    assert names(g, read_diff(g, git(root, "diff")).ids) == {"create"}


def test_a_test_that_goes_through_a_helper_counts(client, tmp_path):
    root = make(
        tmp_path / "work",
        {
            "shop/rules.py": RULES,
            "tests/test_rules.py": "from shop.rules import check_total\n\n\n"
            "def place(total):\n    return check_total(total)\n\n\n"
            "def test_zero():\n    place(0)\n",
        },
    )
    g = index(root)
    report = build(g, [named(g, "check_total")])
    assert not report.missing and report.checks[0].tests == ["test_zero"]


def test_every_caller_is_checked_whatever_comes_before_it(client, tmp_path):
    root = make(
        tmp_path / "work",
        {
            "pay.py": "def rate(total):\n    return total * 1.2\n\n\n"
            "def bill(total):\n    return rate(total)\n",
        },
    )
    g = index(root)
    report = build(g, [named(g, "rate")])
    assert "bill still gets what it expects" in [c.title for c in report.checks]


def test_an_api_answered_by_a_class(client, tmp_path):
    root = make(
        tmp_path / "work",
        {
            "shop/views.py": "from django.views import View\n\n\n"
            "class OrderView(View):\n    def get(self, request):\n"
            "        if request.total <= 0:\n"
            '            raise ValueError("Total must be positive")\n'
            "        return request.total\n",
            "shop/urls.py": "from django.urls import path\n"
            "from shop.views import OrderView\n\n"
            'urlpatterns = [path("orders/", OrderView.as_view())]\n',
        },
    )
    g = index(root)
    endpoint = next(n for n in g.nodes.values() if n.kind == "endpoint")
    report = build(g, [endpoint.id])
    assert "Total must be positive" in [r.text for r in report.rules]


def test_java_tests_are_told_apart_from_their_setup(client, tmp_path):
    test = """package app;
import org.junit.jupiter.api.*;
class CartTest {
  @BeforeEach
  void before() { new Cart().total(0); }
  @Test
  void beforeCheckoutTotalIsZero() { new Cart().total(1); }
}
"""
    root = make(
        tmp_path / "work",
        {
            "src/main/java/app/Cart.java": "package app;\nclass Cart {\n"
            "  int total(int a) { return a * 2; }\n}\n",
            "src/test/java/app/CartTest.java": test,
        },
    )
    g = index(root)
    report = build(g, [named(g, "total")])
    assert [t.name for t in report.tests] == ["beforeCheckoutTotalIsZero"]


def circle(*links):
    files = {}
    for a, b in links:
        files[f"{a}.py"] = (
            f"import {b}\n\n\ndef {a}():\n    return {b}.{b}()\n"
            if b
            else f"def {a}():\n    return 1\n"
        )
    return files


def test_only_a_new_link_makes_a_new_circle(client, tmp_path):
    root = project(tmp_path, circle(("one", "two"), ("two", "three"), ("three", "one")))
    # Taking one member out needs a link that was not there.
    make(root, circle(("two", "one"), ("three", "")))
    commit(root)
    assert compare(root, "HEAD~1", "HEAD")[0].design.cycles
    # Renaming a member does not.
    for path in root.glob("*.py"):
        path.write_text(path.read_text().replace("def two", "def pair"))
        path.write_text(path.read_text().replace("two.two", "two.pair"))
    commit(root)
    assert not compare(root, "HEAD~1", "HEAD")[0].design.cycles


def test_mistakes_in_the_layer_rules_are_explained(client, tmp_path):
    root = project(tmp_path, {"app.py": "def go():\n    return 1\n"})
    (root / ".codeatlas.yml").write_text("forbid:\n  - from: api\n")
    commit(root)
    g = index(root)
    body = {"repo": g.id, "base": "HEAD", "head": "HEAD"}
    reply = client.post("/report", json=body)
    assert reply.status_code == 400 and "is the same" in reply.json()["detail"]
    (root / "app.py").write_text("def go():\n    return 2\n")
    commit(root)
    reply = client.post("/report", json=body | {"base": "HEAD~1"})
    assert reply.status_code == 400 and ".codeatlas.yml" in reply.json()["detail"]


def test_a_project_stays_listed_while_its_files_are_away(client, tmp_path):
    root = make(tmp_path / "work", {"app.py": "def go():\n    return 1\n"})
    g = index(root)
    (root / "app.py").rename(tmp_path / "app.py")
    assert not index(root).sources
    assert [r["id"] for r in client.get("/repos").json()] == [g.id]
    assert client.get(f"/repos/{g.id}/stats").json()["files"] == 1
