from shop.pricing import calculate_total


def test_total_has_tax():
    assert calculate_total([{"price": 10, "quantity": 2}]) == 24


def test_discount_comes_off_before_tax():
    assert calculate_total([{"price": 10, "quantity": 1}], 5) == 6
