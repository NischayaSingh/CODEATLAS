"""The addresses that the desk calls."""

from fastapi import FastAPI

from lending import catalogue, loans, store

app = FastAPI()


@app.post("/loans")
def create_loan(member: str, book: str, today: int, days: int = 14):
    try:
        due = loans.borrow(store.MEMBERS[member], store.BOOKS[book], today, days)
    except loans.NotAllowed as refused:
        return {"refused": str(refused)}
    return {"due": due}


@app.post("/returns")
def create_return(member: str, book: str, today: int):
    fee = loans.give_back(store.MEMBERS[member], store.BOOKS[book], today)
    return {"fee": fee, "owes": store.MEMBERS[member]["owes"]}


@app.get("/books")
def list_books(words: str = "", page: int = 1):
    return {"titles": catalogue.search(words, page)}
