import pytest

from shop.checkout import place_order


def test_an_empty_cart_is_refused():
    with pytest.raises(ValueError):
        place_order({"items": [], "customer": "Ann", "discount": 0})


def test_a_large_order_is_refused():
    items = [{"price": 6000, "quantity": 1}]
    with pytest.raises(ValueError, match="phone call"):
        place_order({"items": items, "customer": "Ann", "discount": 0})
