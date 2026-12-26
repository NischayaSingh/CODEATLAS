"""Calls that are chosen while the program runs."""

import pytest

from codeatlas.indexing.engine import index

APP = """import importlib
from handlers import ROUTES
from tasks import send_email


def save(x): ...
def load(x): ...
def first(x): ...


ACTIONS = {"save": save, "load": (load, 2)}
STEPS = [first]


class Shape:
    def __init__(self):
        self.kinds = {"a": self.area}

    def area(self): ...
    def on_open(self): ...
    def on_close(self): ...
    def other(self): ...

    def handle(self, kind):
        getattr(self, "on_" + kind)()

    def pick(self, kind):
        return self.kinds[kind]()


def run(kind):
    ACTIONS[kind](1)


def run_get(kind):
    action = ACTIONS.get(kind)
    action(1)


def steps():
    for step in STEPS:
        step(1)


def remote(kind):
    ROUTES[kind]()


def plug(name):
    importlib.import_module(f"plugins.{name}")


def later():
    send_email.delay("x")


def table(rows):
    return rows["save"]


def serve(app):
    app.add_api_route("/steps", steps, methods=["GET", "POST"])
    app.add_url_rule("/later", view_func=later)
"""


@pytest.fixture
def g(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    files = {
        "app.py": APP,
        "handlers.py": 'def one(): ...\n\n\nROUTES = {"one": one}\n',
        "tasks.py": "from celery import shared_task\n\n\n"
        "@shared_task\ndef send_email(x): ...\n",
        "plugins/a.py": "X = 1\n",
        "web.ts": "class Page {\n  onOpen() {}\n  onClose() {}\n  other() {}\n"
        "  go(name) {\n    this[`on${name}`]();\n  }\n}\n"
        "const keys = { up: () => move(1), down() {} };\n"
        "export function press(key) {\n  keys[key]?.();\n}\n",
    }
    for path, source in files.items():
        (tmp_path / "app" / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "app" / path).write_text(source)
    return index(tmp_path / "app", persist=False)


def leads(g, name):
    return {
        (g.nodes[e.dst].name, e.resolution)
        for e in g.edges
        if g.nodes[e.src].name == name and e.kind != "CONTAINS"
    }


@pytest.mark.parametrize(
    "name,expected",
    [
        ("run", {"save", "load"}),
        ("run_get", {"save", "load"}),
        ("steps", {"first"}),
        ("remote", {"one"}),
        ("handle", {"on_open", "on_close"}),
        ("pick", {"area"}),
        ("plug", {"a"}),
        ("go", {"onOpen", "onClose"}),
        ("press", {"up", "down"}),
    ],
)
def test_every_choice_is_linked_as_a_guess(g, name, expected):
    assert leads(g, name) == {(n, "heuristic") for n in expected}


def test_plain_lookups_are_left_alone(g):
    assert leads(g, "table") == set()


def test_routes_and_tasks_given_by_a_call(g):
    assert ("steps", "exact") in leads(g, "GET /steps")
    assert ("steps", "exact") in leads(g, "POST /steps")
    assert ("later", "exact") in leads(g, "GET /later")
    assert leads(g, "later") == {("send_email", "exact")}
