import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeatlas.analysis import guardian
from codeatlas.analysis.intel import impact, read_diff
from codeatlas.analysis.report import build
from codeatlas.analysis.rules import boundary, negate, rules_in
from codeatlas.indexing.engine import index

SHOP = {
    "shop/__init__.py": "",
    "shop/config.py": "LIMIT = 500\nNAME = 'shop'\n",
    "shop/models.py": """from django.db import models


class Order(models.Model):
    total = models.IntegerField()


class Audit(models.Model):
    class Meta:
        db_table = "audit_log"
""",
    "shop/rules.py": """from shop import config


def check_total(total):
    # Orders have a floor and a ceiling.
    if total <= 0:
        raise ValueError("Total must be positive")
    if total > config.LIMIT:
        raise ValueError("Total is over the limit")
    return total


def with_tax(total):
    return total * 1.2


def label(name):
    return name.strip()
""",
    "shop/views.py": """from shop.models import Audit, Order
from shop.rules import check_total, label, with_tax


def signed_in(view):
    def inner(request):
        if not request.user:
            return HttpResponseForbidden()
        return view(request)

    return inner


@signed_in
def create(request):
    total = check_total(request.total)
    order = Order(total=with_tax(total))
    order.save()
    return order


def listing(request):
    return Order.objects.filter(total__gt=0)


def later(pool, order):
    pool.submit(remember, order)


def remember(order):
    Audit.objects.create(order=order)
""",
    "shop/urls.py": """from django.urls import path

from shop import views

urlpatterns = [
    path("orders/new/", views.create),
    path("orders/", views.listing),
]
""",
    "tests/test_views.py": """from django.test import TestCase


class ListingTest(TestCase):
    def setUp(self):
        self.url = "/orders/"

    def test_listing(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_redirects(self):
        reply = self.client.get("/orders/")
        self.assertRedirects(reply, "/orders/new/")
""",
}


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "shopkit"
    for path, source in SHOP.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source)
    return root


def named(g, name, kind=None):
    return next(
        n.id for n in g.nodes.values() if n.name == name and kind in (None, n.kind)
    )


def names(g, ids):
    return {g.nodes[i].name for i in ids}


def links(g, kind):
    return {
        (g.nodes[e.src].name, g.nodes[e.dst].name) for e in g.edges if e.kind == kind
    }


def test_orm_classes_are_tables(shop):
    g = index(shop)
    assert {n.name for n in g.nodes.values() if n.kind == "table"} == {
        "shop_order",
        "audit_log",
    }
    assert links(g, "WRITES") == {("create", "shop_order"), ("remember", "audit_log")}
    assert links(g, "READS") == {("listing", "shop_order")}


def test_tests_are_tied_to_the_api_they_request(shop):
    g = index(shop)
    assert links(g, "HTTP_CALLS") == {
        ("test_listing", "ANY /orders/"),
        ("test_redirects", "ANY /orders/"),
    }


def test_decorators_and_callbacks_are_used(shop):
    # Used, though the function that names them does not call them itself.
    used = links(index(shop), "REFERS_TO")
    assert ("create", "signed_in") in used
    assert ("later", "remember") in used


def test_report_answers_the_four_questions(shop):
    g = index(shop)
    report = build(g, [named(g, "check_total")])
    # What breaks, from the API to the database.
    way = report.trails[0]
    assert [s.name for s in way.steps] == ["ANY /orders/new/", "create", "check_total"]
    assert way.steps[-1].changed
    assert (way.branch, way.data[-1].verb, way.data[-1].name) == (
        "create",
        "writes",
        "shop_order",
    )
    # Which business rules.
    assert [(r.text, r.when) for r in report.rules if r.effect == "changed"] == [
        ("Total must be positive", "total <= 0"),
        ("Total is over the limit", "total > config.LIMIT"),
    ]
    # Which tests are missing, and what to try.
    assert report.missing == report.check_count == 3
    assert report.checks[0].hint == "Try total at 0, just below and just above."
    assert "shop_order" in report.checks[-1].hint
    # The verdict and its reasons.
    assert [a.key for a in report.impact.answers] == ["spread", "harm"]
    assert report.impact.answers[0].says == f"{report.impact.risk}%"
    # What uses it saves an order, and that is still wrong after the repair.
    assert "writes to shop_order" in report.impact.answers[1].why
    assert "so it is" in report.impact.says
    assert {
        "1 API depends on it: ANY /orders/new/",
        "It enforces 2 business rules",
    } <= {r.text for r in report.impact.reasons}
    assert "### Test checklist (3 missing)" in report.markdown


def test_verdicts_differ_with_what_is_at_stake(shop):
    g = index(shop)
    level = {
        name: impact(g, [named(g, name)]).level
        for name in ("check_total", "label", "remember")
    }
    assert level == {"check_total": "High", "label": "Low", "remember": "Medium"}


def test_history_and_length_are_said_and_not_counted(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "app"
    root.mkdir()

    def git(*args, when=""):
        env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
        who = ["-c", "user.name=a", "-c", "user.email=a@b.c"]
        subprocess.run(
            ["git", "-C", str(root), *who, *args], check=True, env=env if when else None
        )

    body = "def calm():\n    return 1\n\n\ndef busy():\n    a = 1\n    b = 1\n    return a + b\n"
    git("init", "-q")
    for text, when in (
        (body, "2015-01-01T00:00:00Z"),
        (body.replace("a = 1", "a = 2"), ""),
        (body.replace("a = 1", "a = 2").replace("b = 1", "b = 2"), ""),
    ):
        (root / "app.py").write_text(text)
        git("add", ".")
        git("commit", "-qm", "x", when=when)
    long = "".join(f"    x{i} = {i}\n" for i in range(32))
    (root / "long.py").write_text(f"def long():\n{long}    return x1\n")
    g = index(root)

    def reasons(name):
        return [r.text for r in impact(g, [named(g, name)]).reasons]

    assert "busy was changed 2 times in the last year" in reasons("busy")
    assert not [t for t in reasons("calm") if "changed" in t]
    assert "long is long: 34 lines" in reasons("long")
    # Nothing relies on either, so a mistake in them goes equally far.
    risks = [impact(g, [named(g, n)]).risk for n in ("calm", "busy", "long")]
    assert len(set(risks)) == 1
    # The commits under review do not count as earlier changes.
    text = guardian.review(root, "HEAD~1", "HEAD")["report"]["markdown"]
    assert "busy was changed once in the last year" in text


def test_a_test_that_checks_nothing_is_told_apart(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "app"
    root.mkdir()
    (root / "rules.py").write_text(
        "".join(
            f"def {name}(n):\n    if n > 5:\n        raise ValueError('Too many')\n"
            "    return n\n\n\n"
            for name in ("silent", "partial", "whole")
        )
    )
    (root / "test_rules.py").write_text(
        "import pytest\nfrom rules import partial, silent, whole\n\n\n"
        "def test_silent():\n    silent(1)\n\n\n"
        "def test_partial():\n    assert partial(1) == 1\n\n\n"
        "def test_whole():\n    with pytest.raises(ValueError):\n        whole(9)\n"
    )
    g = index(root)
    found = {n: build(g, [named(g, n)]) for n in ("silent", "partial", "whole")}
    assert {n: r.checks[0].doubt for n, r in found.items()} == {
        "silent": "The tests that run this do not seem to check any result.",
        "partial": "Tests run this, but none seems to look for the refusal.",
        "whole": "",
    }
    assert [r.unsure for r in found.values()] == [1, 1, 0]
    assert "none seems to look for the refusal" in found["partial"].markdown


def test_a_tested_api_needs_no_new_test(shop):
    g = index(shop)
    report = build(g, [named(g, "listing")])
    assert report.missing == 0
    assert {t.name for t in report.tests} == {"test_listing", "test_redirects"}
    assert {g.nodes[i].name for i in report.impact.entries} == {"ANY /orders/"}


def test_an_api_means_the_code_that_answers_it(shop):
    g = index(shop)
    assert names(g, impact(g, [named(g, "ANY /orders/new/")]).changed) == {"create"}


DIFF = """diff --git a/shop/rules.py b/shop/rules.py
--- a/shop/rules.py
+++ b/shop/rules.py
@@ -11,4 +11,4 @@

 def with_tax(total):
-    return total * 1.2
+    return total * 1.25

"""


def test_a_diff_is_read_before_and_after_it_is_applied(shop):
    g = index(shop)
    # Line numbers in a hand-made hunk are off by one, as they are for some tools.
    diff = DIFF.replace("@@ -11,4 +11,4 @@", "@@ -12,4 +12,4 @@")
    before = read_diff(g, diff)
    assert names(g, before.ids) == {"with_tax"}
    assert not before.applied
    assert "not in the indexed code yet" in before.notes()[0]
    rules = shop / "shop/rules.py"
    rules.write_text(rules.read_text().replace("1.2", "1.25"))
    after = read_diff(index(shop), diff)
    assert after.applied and after.ids == before.ids


def test_a_diff_may_start_above_the_project(shop):
    g = index(shop)
    diff = DIFF.replace("shop/rules.py", "services/shopkit/shop/rules.py")
    assert names(g, read_diff(g, diff).ids) == {"with_tax"}
    assert read_diff(g, diff.replace("rules.py", "other.py")).unknown == [
        "services/shopkit/shop/other.py"
    ]


def change(root, path, old, new):
    file = root / path
    source = file.read_text()
    assert old in source
    file.write_text(source.replace(old, new))
    diff = subprocess.check_output(["git", "-C", str(root), "diff"], text=True)
    return read_diff(index(root), diff)


@pytest.mark.parametrize(
    ("path", "old", "new", "expected"),
    [
        # A setting reaches the function that reads it, in another file.
        ("shop/config.py", "500", "900", {"check_total"}),
        ("shop/config.py", "'shop'", "'store'", {"NAME"}),
        # A removed decorator belongs to the function below it.
        ("shop/views.py", "@signed_in\n", "", {"create"}),
        # A comment changes nothing.
        ("shop/rules.py", "    # Orders have a floor and a ceiling.\n", "", None),
        ("shop/rules.py", "from shop import config\n", "import shop\n", set()),
        # New code leaves its neighbours alone.
        (
            "shop/rules.py",
            "\n\ndef label",
            "\n\ndef extra():\n    return 1\n\n\ndef label",
            {"extra"},
        ),
        # Whoever still calls a deleted function breaks.
        (
            "shop/rules.py",
            "def with_tax(total):\n    return total * 1.2\n",
            "",
            {"create"},
        ),
    ],
)
def test_a_diff_names_the_code_that_behaves_differently(shop, path, old, new, expected):
    git = ["git", "-C", str(shop), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.check_call([*git, "init", "-q"])
    subprocess.check_call([*git, "add", "."])
    subprocess.check_call([*git, "commit", "-qm", "start"])
    reading = change(shop, path, old, new)
    g = index(shop)
    if expected is None:
        # The comment sits inside the function, so that is where it is reported.
        expected = {"check_total"}
    assert names(g, reading.ids) == expected
    assert bool(reading.quiet) == (not expected)


def test_guardian_gives_the_same_report(shop):
    git = ["git", "-C", str(shop), "-c", "user.name=t", "-c", "user.email=t@t"]
    (shop / ".codeatlas.yml").write_text(
        "forbid:\n  - {from: domain, kind: CALLS, to: api}\n"
    )
    subprocess.check_call([*git, "init", "-q"])
    subprocess.check_call([*git, "add", "."])
    subprocess.check_call([*git, "commit", "-qm", "start"])
    change(shop, "shop/rules.py", "total > config", "total >= config")
    rules = shop / "shop/rules.py"
    rules.write_text(
        rules.read_text().replace(
            "    return name.strip()",
            "    from shop.views import listing\n\n    return listing(name)",
        )
    )
    subprocess.check_call([*git, "commit", "-qam", "change"])
    review = guardian.review(shop, "HEAD~1", "HEAD")
    report = review["report"]
    assert {s["name"] for s in report["changed"]} == {"check_total", "label"}
    assert report["design"]["violations"] == ["label calls listing"]
    assert (review["risk"], review["level"]) == (100, "High")
    text = guardian.markdown(review)
    assert "## Change report: high risk" in text
    assert "### Layer rules broken (1)" in text


def test_report_api_explains_what_it_cannot_read(shop, monkeypatch):
    from codeatlas.api import app

    g = index(shop)
    client = TestClient(app)

    def send(**body):
        reply = client.post("/report", json={"repo": g.id, **body})
        return reply.status_code, reply.json()

    status, reply = send(diff=DIFF.replace("@@ -11,4 +11,4 @@", "@@ -12,4 +12,4 @@"))
    assert status == 200
    assert reply["subject"] == "with_tax"
    assert reply["notes"]
    assert send(ids=[named(g, "create")])[0] == 200
    for body, said in (
        ({}, "Choose the code"),
        ({"ids": ["gone"]}, "Choose the code"),
        ({"diff": "please change the tax"}, "does not look like a diff"),
        ({"diff": DIFF.replace("rules.py", "other.py")}, "None of the files"),
        ({"base": "HEAD~1"}, "revision"),
    ):
        status, reply = send(**body)
        assert status == 400, body
        assert said in reply["detail"]


def test_a_project_indexed_by_an_older_version_is_read_again(shop, monkeypatch):
    from codeatlas.indexing import store
    from codeatlas.indexing.engine import db

    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    monkeypatch.setattr(store, "renewed", set())
    g = index(shop)
    old = g.model_copy(update={"version": "", "edges": []})
    with db() as conn:
        conn.execute(
            "insert or replace into repos values(?,?,?)",
            (g.id, str(shop), old.model_dump_json()),
        )
    assert len(store.load(g.id).edges) == len(g.edges)


def test_refresh_reads_the_folder_again(shop, monkeypatch):
    import time

    from codeatlas.api import app

    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    g = index(shop)
    (shop / "shop/extra.py").write_text("def added():\n    return 1\n")
    client = TestClient(app)
    job = client.post(f"/repos/{g.id}/refresh").json()
    for _ in range(200):
        job = client.get("/jobs/" + job["id"]).json()
        if job["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert (job["state"], job["repo"]) == ("done", g.id)
    found = client.get("/search", params={"repo": g.id, "q": "added"}).json()
    assert [n["name"] for n in found][:1] == ["added"]
    assert client.post("/repos/unknown/refresh").status_code == 404


def rules_of(tmp_path, monkeypatch, name, source):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "code"
    root.mkdir(exist_ok=True)
    (root / name).write_text(source)
    g = index(root, persist=False)
    return [
        (r.kind, r.text, r.when)
        for n in g.nodes.values()
        if n.kind in {"function", "method", "paragraph"}
        for r in rules_in(g, n, own=True)
    ]


def test_rules_are_read_from_java(tmp_path, monkeypatch):
    source = """class Transfers {
    Status transfer(Account from, BigDecimal amount) {
        if (amount.signum() <= 0) {
            throw new IllegalArgumentException("Amount must be positive");
        }
        if (from.getBalance().compareTo(amount) < 0) {
            return Status.DECLINED;
        }
        BigDecimal fee = amount.multiply(RATE);
        return Status.PAID;
    }
}
"""
    assert rules_of(tmp_path, monkeypatch, "Transfers.java", source) == [
        ("refusal", "Amount must be positive", "amount <= 0"),
        ("refusal", "Declined", "from.getBalance() < amount"),
        ("calculation", "BigDecimal fee = amount.multiply(RATE)", ""),
    ]


def test_rules_are_read_from_web_replies(tmp_path, monkeypatch):
    source = """def show(request, key):
    if request.method == "POST":
        error = None
        if not request.form["title"]:
            error = "Title is required."
    try:
        item = find(key)
    except ItemNotFound:
        abort(404)
    if item.owner != request.user:
        raise HTTPException(403, "Not yours")
    if item.broken:
        raise NotImplementedError("later")
    raise ValueError("always")
"""
    assert rules_of(tmp_path, monkeypatch, "web.py", source) == [
        ("refusal", "Title is required", 'not request.form["title"]'),
        ("refusal", "Not found (HTTP 404)", "“Item not found” is raised"),
        ("refusal", "Not yours", "item.owner != request.user"),
    ]


def test_limits_suggest_the_values_around_them(tmp_path, monkeypatch):
    from codeatlas.analysis.rules import Rule

    def hint(when):
        return boundary(
            Rule(
                kind="refusal",
                text="",
                when=when,
                node="",
                name="",
                path="",
                line=1,
                checked=1,
            )
        )

    assert hint("age < 18 and not guardian") == (
        "Try age at 18, just below and just above."
    )
    assert hint("name == ''") == ""
    assert negate("age < 18") == "age >= 18"
    assert negate("not ready") == "ready"
    assert negate("a > 1 and b > 1") == "not (a > 1 and b > 1)"


def test_the_pull_request_comment_fits_and_can_be_found_again():
    short = guardian.markdown({"report": {"markdown": "## Report\nfine"}})
    assert short == guardian.MARK + "\n## Report\nfine"
    rows = "\n".join(["```", *["- a line of the report"] * 5000, "```"])
    long = guardian.markdown({"report": {"markdown": rows}})
    assert len(long) < 65_536 and long.count("\n```") == 2
    assert long.endswith("_The rest was left out, as the report is too long._")


def test_a_changed_test_is_no_risk(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "app"
    root.mkdir()
    (root / "shop.py").write_text(
        "def save(db):\n    db.execute('INSERT INTO orders VALUES (1)')\n"
    )
    (root / "test_shop.py").write_text(
        "from shop import save\n\n\ndef test_save():\n    save(None)\n"
    )
    g = index(root)
    result = impact(g, [named(g, "test_save")])
    assert (result.risk, result.reasons[0].text) == (0, "It only changes tests")
    assert "write to orders" in impact(g, [named(g, "save")]).answers[1].why


def test_the_risk_rests_on_what_was_measured(shop, tmp_path, monkeypatch):
    """The numbers on the screen, in the guide and in the formula are the same."""
    from codeatlas.accuracy import planted, study
    from codeatlas.analysis.risk import HIGH, MEDIUM, chances, spreads

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    g = index(shop)
    for node in g.nodes.values():
        found = impact(g, [node.id])
        far = [a for a in found.answers if a.key == "spread"]
        assert not far or far[0].measured and far[0].says == f"{found.risk}%"
        assert not any(a.measured for a in found.answers if a.key == "harm")
    # More users never make a mistake travel less far.
    shares = [spreads(n) for n in range(100)]
    assert shares == sorted(shares) and shares[0] < MEDIUM < HIGH <= shares[-1]
    guide = (Path(__file__).parents[2] / "docs/RISK.md").read_text()
    impacts = (Path(__file__).parents[2] / "docs/AI_IMPACT.md").read_text()
    found = planted()
    for t in found.trials:
        row = f"| {t.project} | {t.mistakes} | {t.spread} | {t.before:.0%} | {t.now:.0%} |"
        assert row in guide
        # It has to do better than the points that it replaced, and than chance.
        assert t.now > max(t.before, 0.5)
    # COBOL has numbers of its own, from jobs that were run.
    cobol, trial = found.cobol, found.cobol.trial
    row = f"| {trial.project} | {trial.mistakes} | {trial.spread} "
    assert row + f"| {trial.before:.0%} | {trial.now:.0%} |" in guide
    assert f"{cobol.start} + {cobol.slope} × ln(1 + files)" in guide
    assert trial.now > max(trial.before, 0.5)
    for s in trial.groups:
        assert f"| {s.users} | {s.mistakes} | {s.spread:.0%} | {s.said:.0%} |" in guide
    shares = [spreads(n, cobol=True) for n in range(100)]
    assert shares == sorted(shares) and shares[0] < MEDIUM < HIGH <= shares[-1]
    for c in chances():
        assert f"| {c.after} | {c.changed} of {c.edits} | {c.percent}% |" in guide
        assert f"{c.percent}% when" in impacts
    # Only the project it was learned from is not new to it.
    assert [t.unseen for t in found.trials] == [False, True]
    assert f"{study().functions:,} functions" in guide
