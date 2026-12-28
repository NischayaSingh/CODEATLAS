from shop.newsletter import subject


def test_subject_names_the_month():
    assert subject("May") == "New this May"
