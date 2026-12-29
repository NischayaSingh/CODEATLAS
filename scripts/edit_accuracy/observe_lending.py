"""What the lending desk answers to many inputs, as JSON. Runs inside a copy of it."""

import json

TITLES = [
    "Dune",
    "Emma",
    "Ulysses",
    "Momo",
    "Heidi",
    "Dracula",
    "Lost Dune",
    "Torn Dune",
]


def fresh():
    from lending import store

    store.MEMBERS.clear(), store.BOOKS.clear(), store.LOANS.clear()
    for name, age in (("adult", 30), ("child", 10)):
        store.MEMBERS[name] = {"id": name, "age": age, "blocked": False, "owes": 0}
    for title in TITLES:
        state = {"Lost Dune": "lost", "Torn Dune": "repair"}.get(title, "ok")
        store.BOOKS[title] = {"id": title, "title": title, "state": state, "copies": 1}
    return store


def outcome(call):
    try:
        return json.dumps(call())
    except Exception as exc:  # noqa: BLE001 - a crash is an outcome too
        return f"{type(exc).__name__}: {exc}"


def loan(days=14, **member):
    def call():
        from lending.api import create_loan

        store = fresh()
        held, copies = member.pop("held", 0), member.pop("copies", 1)
        store.MEMBERS["adult"].update(member)
        for n in range(held):
            store.LOANS.append({"member": "adult", "book": f"other {n}", "due": 9})
        store.BOOKS["Dune"]["copies"] = copies
        return create_loan("adult", "Dune", 100, days)

    return outcome(call)


def giving_back(who, late):
    def call():
        from lending.api import create_return

        store = fresh()
        store.LOANS.append({"member": who, "book": "Dune", "due": 100})
        return create_return(who, "Dune", 100 + late)

    return outcome(call)


def books(words, page=1, untitled=""):
    def call():
        from lending.api import list_books

        store = fresh()
        if untitled:
            store.BOOKS["untitled"] = {"id": "untitled", "state": untitled}
        return list_books(words, page)["titles"]

    return outcome(call)


def morning(until_due):
    def call():
        from lending.reminders import send_reminders

        fresh().LOANS.append({"member": "adult", "book": "Dune", "due": 100})
        return send_reminders(100 - until_due)

    return outcome(call)


def observed():
    loans = {f"a loan of {n} days": loan(n) for n in (1, 14, 27, 28, 29, 60)}
    loans |= {f"a member who owes {n}": loan(owes=n) for n in (19, 20, 21)}
    loans |= {f"a member with {n} books": loan(held=n) for n in (4, 5, 6)}
    loans["a blocked member"] = loan(blocked=True)
    loans["a book with no copy left"] = loan(copies=0)
    loans["a blocked member, no copy left"] = loan(blocked=True, copies=0)
    found = {
        f"{words!r}, page {page}": books(words, page)
        for words in ("", "dune", " dune ", "DUNE", "lost", "torn", "zzz")
        for page in (1, 2, 3)
    }
    # Records that are not whole, which a model thought of and the first key did not.
    for state in ("ok", "lost", "repair"):
        found[f"'dune', and a book in state {state!r} without a title"] = books(
            "dune", untitled=state
        )
    late = (-1, 0, 1, 2, 3, 4, 5, 6, 13, 43, 44, 60, 83, 100)
    return {
        "create_loan": loans,
        "create_return": {
            f"{who}, {n} days late": giving_back(who, n)
            for who in ("adult", "child")
            for n in late
        },
        "list_books": found,
        "send_reminders": {f"due in {n} days": morning(n) for n in (-1, 0, 1, 2, 3)},
    }


if __name__ == "__main__":
    print(json.dumps(observed()))
