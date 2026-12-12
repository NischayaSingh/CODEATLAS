from services.payments import validate


def checkout():
    for amount in (15, 23, 40):
        validate(amount)


if __name__ == "__main__":
    checkout()
