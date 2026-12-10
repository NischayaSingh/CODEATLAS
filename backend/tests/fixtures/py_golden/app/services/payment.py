from .base import Base
from ..data import ledger as storage
from ..domain.amount import validate


class Payment(Base):
    def normalize(self, amount):
        return super().normalize(amount)

    def post(self, amount):
        def prepare(value):
            return validate(value)

        return storage.record(self.normalize(prepare(amount)))
