"""Calls made through objects: attributes, return types, loops and chains."""

import pytest

from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.indexing.engine import index

REPO = """
class Repo:
    def save(self, item): ...
    def find(self) -> "Repo": ...
    def __len__(self): ...


class Audit(Repo):
    def record(self): ...


def make_repo() -> Repo:
    return Repo()


def all_repos() -> list[Repo]:
    return [Repo()]


def untyped(kind):
    return Repo() if kind else Audit()


shared = Audit()


class Mixin:
    def save(self, item):
        return super(Mixin, self).save(item)
"""

SERVICE = """
from typing import Optional

from app.repo import Audit, Repo, all_repos, make_repo, shared, untyped


class Base:
    def __init__(self):
        self.audit = Audit()


class Service(Base):
    cache: "Repo"

    def __init__(self, repo: Repo, spare: Optional[Repo] = None):
        super().__init__()
        self.repo = repo
        self.spare = spare
        self.made = make_repo()

    def injected(self):
        self.repo.save(1)

    def optional(self):
        self.spare.save(1)

    def from_factory(self):
        self.made.save(1)

    def class_annotation(self):
        self.cache.save(1)

    def from_base(self):
        self.audit.record()

    def inherited_member(self):
        self.audit.save(1)

    def returned(self):
        make_repo().save(1)

    def returned_local(self):
        found = make_repo()
        found.save(1)

    def chained(self):
        self.repo.find().save(1)

    def context(self):
        with Repo() as opened:
            opened.save(1)

    def looped(self, repos: list[Repo]):
        for each in repos:
            each.save(1)

    def looped_return(self):
        for each in all_repos():
            each.save(1)

    def comprehension(self):
        return [each.save(1) for each in all_repos()]

    def module_instance(self):
        shared.record()


def shadowed(shared):
    shared.record()


def guesswork():
    thing = untyped()
    thing.save(1)
"""


@pytest.fixture
def calls(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    app = tmp_path / "project" / "app"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text("")
    (app / "repo.py").write_text(REPO)
    (app / "service.py").write_text(SERVICE)
    g = index(tmp_path / "project", persist=False)
    found = {}
    for e in g.edges:
        if e.kind == "CALLS" and e.resolution != "unresolved":
            source = g.nodes[e.src].qualname.removeprefix("app.service.")
            found.setdefault(source, set()).add(
                g.nodes[e.dst].qualname.removeprefix("app.repo.")
            )
    return found


def test_super_in_a_mixin_is_not_a_call_to_itself(calls):
    assert "Mixin.save" not in calls.get("app.repo.Mixin.save", set())


@pytest.mark.parametrize(
    "source,target",
    [
        ("Service.injected", "Repo.save"),
        ("Service.optional", "Repo.save"),
        ("Service.from_factory", "Repo.save"),
        ("Service.class_annotation", "Repo.save"),
        ("Service.from_base", "Audit.record"),
        ("Service.inherited_member", "Repo.save"),
        ("Service.returned", "Repo.save"),
        ("Service.returned_local", "Repo.save"),
        ("Service.chained", "Repo.save"),
        ("Service.context", "Repo.save"),
        ("Service.looped", "Repo.save"),
        ("Service.looped_return", "Repo.save"),
        ("Service.comprehension", "Repo.save"),
        ("Service.module_instance", "Audit.record"),
    ],
)
def test_call_through_an_object_is_resolved(calls, source, target):
    assert target in calls.get(source, set())


@pytest.mark.parametrize(
    "source,target",
    [
        # A parameter hides the module's object of the same name.
        ("shadowed", "Audit.record"),
        # untyped() may return either of two things, so nothing is guessed.
        ("guesswork", "Repo.save"),
    ],
)
def test_unknown_types_are_not_guessed(calls, source, target):
    assert target not in calls.get(source, set())


JAVA = {
    "Account.java": """
package bank;
public class Account {
    public void debit() {}
    public Account parent() { return this; }
}
""",
    "Accounts.java": """
package bank;
public interface Accounts extends JpaRepository<Account, Long> {}
""",
    "Lookup.java": """
package bank;
public interface Lookup {
    Optional<Account> byName(String name);
}
""",
    "Payments.java": """
package bank;
public class Payments {
    private final Accounts accounts;
    private final Lookup lookup;

    public void chained() { accounts.findById(1L).debit(); }
    public void wrapped() { lookup.byName("a").orElseThrow().debit(); }
    public void twice() { accounts.findById(1L).parent().debit(); }
    public void inferred() { var found = accounts.findById(1L); found.debit(); }
    public void qualified() { this.accounts.findById(1L).debit(); }
}
""",
}


@pytest.mark.parametrize(
    "method", ["chained", "wrapped", "twice", "inferred", "qualified"]
)
def test_java_call_on_a_returned_object_is_resolved(method, tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    project = tmp_path / "project"
    project.mkdir()
    for name, source in JAVA.items():
        (project / name).write_text(source)
    g = index(project, persist=False)
    assert (f"bank.Payments.{method}", "bank.Account.debit") in {
        (g.nodes[e.src].qualname, g.nodes[e.dst].qualname)
        for e in g.edges
        if e.kind == "CALLS" and e.resolution != "unresolved"
    }


def test_a_standard_module_is_not_a_file_of_the_same_name(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    files = {
        "pack/__init__.py": "",
        "pack/types.py": "class SimpleNamespace:\n    pass\n",
        "pack/shapes.py": "def circle():\n    return 1\n",
        "pack/use.py": "import types\n\n\ndef std():\n    return types.SimpleNamespace()\n",
        "pack/own.py": "from . import types\n\n\ndef own():\n"
        "    return types.SimpleNamespace()\n",
    }
    for path, text in files.items():
        (tmp_path / "p" / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "p" / path).write_text(text)
    g = index(tmp_path / "p", persist=False)
    users = {
        g.nodes[e.src].path
        for e in g.edges
        if e.dst in g.nodes
        and g.nodes[e.dst].path == "pack/types.py"
        and e.kind != "CONTAINS"
        and g.nodes[e.src].path != "pack/types.py"
    }
    # Python never takes the file for `import types`. It takes it for the other one.
    assert "pack/use.py" not in users and "pack/own.py" in users


def test_what_a_decorator_returns_is_felt_by_what_it_decorates(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    deco = "def doubled(fn):\n    def inner():\n        return fn() * 2\n\n    return inner\n"
    shop = "from deco import doubled\n\n\n@doubled\ndef price():\n    return 4\n"
    (tmp_path / "p").mkdir()
    (tmp_path / "p/deco.py").write_text(deco)
    (tmp_path / "p/shop.py").write_text(shop)
    g = index(tmp_path / "p", persist=False)
    a = analyse(g, [Draft(path="deco.py", text=deco.replace("* 2", "* 3"))])
    assert [f.path for f in a.files if f.role != "test"] == ["shop.py"]
