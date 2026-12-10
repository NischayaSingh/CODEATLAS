from .model import Transaction


def record(amount):
    return Transaction(amount)


def save(session, item: Transaction):
    session.add(item)
    session.commit()


def history(connection):
    return connection.execute("SELECT amount FROM transactions")
