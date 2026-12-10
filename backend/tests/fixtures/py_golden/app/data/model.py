class Transaction:
    __tablename__ = "transactions"

    def __init__(self, amount):
        self.amount = amount
