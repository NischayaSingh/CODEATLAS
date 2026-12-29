"""Borrowing a book and giving it back."""

from lending import members, store
from lending.fees import late_fee

LONGEST = 28


class NotAllowed(Exception):
    """A loan that the desk turns down."""


def due_day(today, days):
    return today + min(days, LONGEST)


def borrow(member, book, today, days):
    if not members.may_borrow(member):
        raise NotAllowed("This member may not borrow now")
    if book["copies"] == 0:
        raise NotAllowed("No copy is left")
    due = due_day(today, days)
    store.lend(member, book, due)
    return due


def give_back(member, book, today):
    loan = store.loan_of(member, book)
    fee = late_fee(loan["due"], today, members.is_child(member))
    store.close(loan, book)
    member["owes"] += fee
    return fee
