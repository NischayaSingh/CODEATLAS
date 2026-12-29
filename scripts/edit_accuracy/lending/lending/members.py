"""Who may borrow."""

from lending import store

ADULT = 18
MOST_BOOKS = 5
MOST_OWED = 20


def is_child(member):
    return member["age"] < ADULT


def may_borrow(member):
    if member["blocked"]:
        return False
    return store.count_loans(member) < MOST_BOOKS and member["owes"] <= MOST_OWED
