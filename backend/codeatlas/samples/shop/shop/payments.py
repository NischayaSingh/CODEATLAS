"""Which payments the shop takes online."""

ONLINE_LIMIT = 5000


def check_payment(total):
    """Refuses an order that has to be paid in another way."""
    if total > ONLINE_LIMIT:
        raise ValueError("Orders this large need a phone call")
