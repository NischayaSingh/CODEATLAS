"""What an order costs."""

TAX_RATE = 0.2


def calculate_total(items, discount=0):
    """The price of a cart, with tax."""
    subtotal = sum(item["price"] * item["quantity"] for item in items)
    return round((subtotal - discount) * (1 + TAX_RATE), 2)


def format_price(amount):
    return f"£{amount:.2f}"
