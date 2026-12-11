from fastapi import FastAPI
from services.payments import post_transaction
from data.ledger import balance

app = FastAPI()


@app.post("/transactions")
def create_transaction(amount: int):
    return post_transaction(amount)


@app.get("/balance")
def get_balance():
    return balance()
