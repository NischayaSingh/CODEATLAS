"""Verification test of the CodeAtlas team: which orders the shop takes online.

It stands outside of the sample shop on purpose. A language model that is asked about
an edit gets tests of the shop to read, and this one would tell it the answer. The same
file runs against the original and against the edit.
"""

import pytest
from fastapi.testclient import TestClient
from shop import checkout
from shop.api.orders import app

# The price of the cart, what it comes to with 20% tax, and what the original does.
CASES = {
    "just-below": (4166.66, 4999.99, "accepted"),
    "exactly-at": (4166.67, 5000.00, "accepted"),
    "just-above": (4166.68, 5000.02, "refused"),
}


@pytest.mark.parametrize("case", CASES)
def test_order_around_the_limit(case, monkeypatch):
    price, total, expected = CASES[case]
    saved = []
    # Not stored, so that the test needs no database.
    monkeypatch.setattr(
        checkout, "save_order", lambda customer, total: saved.append(total) or 1
    )
    items = [{"price": price, "quantity": 1}]
    assert checkout.calculate_total(items) == total
    try:
        cart = {"items": items, "customer": "Ann", "discount": 0}
        reply = TestClient(app).post("/orders", json=cart)
        outcome = "accepted" if reply.json() == {"order": 1} else reply.text
    except ValueError as exc:
        assert "phone call" in str(exc)
        outcome = "refused"
    assert outcome == expected
    assert saved == ([total] if expected == "accepted" else [])
