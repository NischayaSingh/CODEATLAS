def validate(value):
    if value <= 0:
        raise ValueError("amount must be positive")
    return value
