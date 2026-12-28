"""What a project is about, read from its README and its code."""

import pytest
from fastapi.testclient import TestClient

from codeatlas.api import app
from codeatlas.indexing.engine import index
from codeatlas.indexing.readme import introduction, opening
from codeatlas.indexing.samples import SAMPLES, folder
from codeatlas.views.gist import brief, docstring, gist

SHOP = """# Corner shop

[![build](https://img.example/b.svg)](https://ci.example)

> Work in progress.

Corner shop takes **orders** for a [small bakery](https://example.com). It prices them
and tells the baker what to make.

## Install

Run the installer.
"""

CODE = '''"""Orders of the shop."""
import sqlite3
from fastapi import FastAPI

app = FastAPI()


@app.post("/orders")
def create_order(name: str, amount: int):
    """Take an order for a cake."""
    check_order(amount)
    save_order(name, amount)


@app.get("/orders")
def list_orders():
    return sqlite3.connect("shop.db").execute("SELECT * FROM orders").fetchall()


def check_order(amount):
    if amount > 40:
        raise ValueError("The baker cannot make so many")


def save_order(name, amount):
    db = sqlite3.connect("shop.db")
    db.execute("INSERT INTO orders VALUES (?, ?)", (name, amount))
'''


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    root = tmp_path / "corner-shop"
    root.mkdir()
    (root / "README.md").write_text(SHOP)
    (root / "orders.py").write_text(CODE)
    return root


def test_the_opening_is_the_first_text_that_says_something():
    said = opening(SHOP)
    assert said.startswith("Corner shop takes orders for a small bakery.")
    assert "Install" not in said and "http" not in said
    assert opening("Title\n=====\n\nA library to read the tides of the sea.\n") == (
        "A library to read the tides of the sea."
    )
    assert opening("# Only a title") == ""


def test_a_package_file_can_stand_in_for_a_readme(tmp_path):
    (tmp_path / "package.json").write_text(
        '{"description": "Books the meeting rooms of an office."}'
    )
    assert introduction(tmp_path, ["package.json"]) == (
        "package.json",
        "Books the meeting rooms of an office.",
    )
    assert introduction(tmp_path, ["src/README.md"]) == ("", "")


def test_the_gist_says_what_it_is_does_and_is_about(shop):
    g = index(shop)
    found = gist(g)
    assert found.about.startswith("Corner shop takes orders")
    assert found.source == "README.md"
    assert {a.title: a.text for a in found.does}["Create order"] == (
        "Take an order for a cake."
    )
    order = found.ideas[0]
    assert order.name == "Order" and order.id in g.nodes
    assert "Kept in" in order.text
    names = [leg.name for leg in found.journey]
    assert names[0] == "POST /orders" and names[-1].lower() == "orders"
    assert "saved" in found.journey[-1].text
    assert {"FastAPI", "SQLite"} <= {t.name for t in found.tools}
    # Everything it names can be shown in the code.
    for part in (found.does, found.ideas, found.journey):
        assert all(p.id in g.nodes for p in part)


def test_without_a_readme_the_code_speaks(shop):
    (shop / "README.md").unlink()
    found = gist(index(shop))
    assert found.source == ""
    assert found.about.startswith("corner-shop is a web service about order")


def test_a_changed_readme_is_read_again(shop):
    index(shop)
    (shop / "README.md").write_text("# Shop\n\nIt now sells bread and nothing else.\n")
    assert gist(index(shop)).about == "It now sells bread and nothing else."


def test_a_description_belongs_to_its_own_code():
    # The text of the next function says nothing about a class that has none.
    rows = ["class Plan(Base):", "    size: int", "", "def f():", '    """Other."""']
    assert docstring(rows) == ""
    rows = ["@wraps(", "    a)", "def f(", "    x: int,", "):", '    """Own."""']
    assert docstring(rows) == "Own."
    assert brief("Read the account: all of it") == "Read the account"
    assert len(brief("word " * 40)) <= 71


@pytest.mark.parametrize("key", list(SAMPLES))
def test_every_sample_has_a_gist(key, tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    if not folder(key).is_dir():
        pytest.skip("run make demo for this one")
    g = index(folder(key), persist=False)
    found = gist(g)
    assert found.about and found.shape.startswith("It is ")
    assert found.ideas and all(i.text and i.id in g.nodes for i in found.ideas)


def test_the_answers_and_the_page_tell_the_same(shop):
    g = index(shop)
    client = TestClient(app)
    page = client.get(f"/repos/{g.id}/gist").json()
    assert page["about"].startswith("Corner shop takes orders")
    for question in (
        "What is this project about?",
        "Give me the gist",
        "What are the main concepts?",
    ):
        said = client.post("/ai/ask", json={"repo": g.id, "question": question}).text
        assert "Corner shop takes orders" in said, question
    assert client.get("/repos/none/gist").status_code == 404
