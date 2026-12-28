"""The addresses that the website calls."""

from fastapi import FastAPI

from shop.checkout import place_order
from shop.invoices import invoice_text
from shop.storage import find_order

app = FastAPI()


@app.post("/orders")
def create_order(cart: dict):
    return {"order": place_order(cart)}


@app.get("/orders/{number}")
def read_order(number: int):
    return find_order(number)


@app.post("/invoices")
def create_invoice(order: dict):
    return {"text": invoice_text(order)}
