"""What the customer gets on paper."""

from shop.pricing import calculate_total, format_price


def invoice_text(order):
    total = calculate_total(order["items"])
    return f"{order['customer']} owes {format_price(total)}"
