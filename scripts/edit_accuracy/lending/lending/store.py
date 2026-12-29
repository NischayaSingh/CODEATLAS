"""The members, the books and the loans, kept in memory."""

MEMBERS = {}
BOOKS = {}
LOANS = []


def lend(member, book, due):
    book["copies"] -= 1
    LOANS.append({"member": member["id"], "book": book["id"], "due": due})


def loan_of(member, book):
    for loan in LOANS:
        if loan["member"] == member["id"] and loan["book"] == book["id"]:
            return loan
    raise KeyError(book["id"])


def close(loan, book):
    LOANS.remove(loan)
    book["copies"] += 1


def count_loans(member):
    return sum(loan["member"] == member["id"] for loan in LOANS)


def on_shelf():
    """Every book that the library still owns."""
    return [book for book in BOOKS.values() if book["state"] != "lost"]
