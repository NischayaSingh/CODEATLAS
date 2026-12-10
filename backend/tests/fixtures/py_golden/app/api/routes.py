from fastapi import APIRouter
from ..services.payment import Payment as Processor

router = APIRouter()


@router.post("/transactions")
def create_transaction(amount):
    payment = Processor()
    return payment.post(amount)
