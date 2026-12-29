"""Finding a book."""

from lending import store

PAGE = 3
HIDDEN = {"lost", "repair"}


def search(words, page=1):
    words = words.strip().lower()
    found = [
        book["title"]
        for book in store.on_shelf()
        if words in book["title"].lower() and book["state"] not in HIDDEN
    ]
    return sorted(found)[(page - 1) * PAGE : page * PAGE]
