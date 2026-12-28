"""Mail to subscribers. Nothing here depends on prices."""


def subject(month):
    return f"New this {month}"


def unsubscribe(address, addresses):
    return [known for known in addresses if known != address]
