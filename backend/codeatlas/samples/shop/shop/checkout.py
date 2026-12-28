"""Turns a cart into an order."""

from shop import payments
from shop.pricing import calculate_total
from shop.storage import save_order


def place_order(cart):
    if not cart["items"]:
        raise ValueError("The cart is empty")
    total = calculate_total(cart["items"], cart["discount"])
    payments.check_payment(total)
    return save_order(cart["customer"], total)
