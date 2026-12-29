from lending import catalogue, store


def test_a_book_is_found_by_a_word(monkeypatch):
    monkeypatch.setattr(store, "BOOKS", {"d": {"title": "Dune", "state": "ok"}})
    assert catalogue.search("dune") == ["Dune"]
