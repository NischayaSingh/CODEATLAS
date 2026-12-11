from data.ledger import record


def validate(amount):
    if amount <= 0:
        raise ValueError("Amount must be positive")
    return amount


def post_transaction(amount):
    return record(validate(amount))
