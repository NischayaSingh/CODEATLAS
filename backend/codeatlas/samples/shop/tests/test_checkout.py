import pytest

from shop.checkout import place_order


def test_an_empty_cart_is_refused():
    with pytest.raises(ValueError):
        place_order({"items": [], "customer": "Ann", "discount": 0})
