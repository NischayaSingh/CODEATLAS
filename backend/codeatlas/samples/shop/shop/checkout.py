"""Turns a cart into an order."""

from shop.pricing import calculate_total
from shop.storage import save_order


def place_order(cart):
    if not cart["items"]:
        raise ValueError("The cart is empty")
    total = calculate_total(cart["items"], cart["discount"])
    if total > 5000:
        raise ValueError("Orders over 5000 need a phone call")
    return save_order(cart["customer"], total)
