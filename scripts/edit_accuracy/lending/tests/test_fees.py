from lending.fees import late_fee


def test_a_few_days_are_free():
    assert late_fee(10, 12) == 0


def test_a_late_book_costs():
    assert late_fee(10, 17) == 1.0
