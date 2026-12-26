"""Which tests a change report puts first, and what it admits it cannot follow."""

from codeatlas.accuracy import choosing, measured
from codeatlas.analysis.intel import network
from codeatlas.analysis.report import build
from codeatlas.analysis.selection import at_home, words
from codeatlas.indexing.engine import index

SHOP = {
    "shop/pay.py": """
import stripe
from .rules import limit


def make_gateway(name):
    return Gateway()


gateway = make_gateway


class Gateway:
    def charge(self, amount):
        if amount > limit():
            raise ValueError("too much")
        return stripe.Charge.create(amount=amount)


def checkout(basket, by: Gateway = None):
    if not by:
        by = something()
    basket.lock()
    return by.charge(basket.total)
""",
    "shop/rules.py": "def limit():\n    return 100\n",
    "shop/page.py": "def banner():\n    return 'hello'\n",
    "tests/test_pay.py": """
from shop.pay import Gateway, checkout


def test_charge_refuses_too_much():
    assert Gateway().charge(500)


def test_checkout():
    assert checkout(None)
""",
    "tests/test_page.py": """
from shop.page import banner


def test_banner():
    assert banner() == "hello"
""",
    "tests/test_words.py": """
def test_gateway_charge_limit(client):
    said = client.post("/pay", {"gateway": "stripe", "charge": 500, "amount": 1})
    assert "too much" in said, "the Gateway must refuse to charge past its limit"
""",
}


def shop(tmp_path, monkeypatch, files=SHOP):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "repo"
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return index(root, persist=False)


def report(g, name):
    key = next(i for i, n in g.nodes.items() if n.qualname == name)
    return build(g, [key], network(g), recent=False)


def test_the_nearest_test_comes_first(tmp_path, monkeypatch):
    found = report(shop(tmp_path, monkeypatch), "shop.pay.Gateway.charge")
    names = [t.name for t in found.tests]
    assert names[0] == "test_charge_refuses_too_much"
    assert "test_checkout" in names and "test_banner" not in names
    verbs = {t.name: t.verb for t in found.tests}
    assert verbs["test_checkout"] == "runs the change"
    # No call leads there, but it speaks of the same things.
    assert verbs["test_gateway_charge_limit"] == "names the same things"


def test_a_declared_type_outlives_a_new_value(tmp_path, monkeypatch):
    g = shop(tmp_path, monkeypatch)
    calls = {
        (g.nodes[e.src].name, g.nodes[e.dst].name) for e in g.edges if e.kind == "CALLS"
    }
    assert ("checkout", "charge") in calls


def test_it_says_where_it_stops(tmp_path, monkeypatch):
    found = report(shop(tmp_path, monkeypatch), "shop.pay.Gateway.charge")
    stops = {(s.by, s.name): s.known for s in found.stops}
    assert stops["charge", "stripe.Charge.create"] is True
    assert stops["checkout", "basket.lock"] is False
    assert not any(name.startswith("ValueError") for _, name in stops)
    assert "Where this analysis stops" in found.markdown


def test_words_are_split_like_names():
    assert words("sendMail to_user return") == [
        *sorted({"sendmail", "send", "mail"}, key=words("sendMail").index),
        *sorted({"to_user", "user"}, key=words("to_user").index),
    ]
    assert at_home("tests/test_filters.py", {"filters"})
    assert not at_home("tests/test_page.py", {"filters"})


def test_the_trust_figures_are_measured_not_perfect():
    rows = {m.language: m for m in measured()}
    assert {"Python", "TypeScript and JavaScript", "Solidity"} <= rows.keys()
    for row in rows.values():
        assert row.checked > 100 and 0 < row.recall < 1
    found = choosing()
    assert found.pulls >= 30 and {w.name for w in found.ways} >= {"codeatlas", "folder"}
