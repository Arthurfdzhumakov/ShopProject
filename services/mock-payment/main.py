from fastapi import FastAPI
from pydantic import BaseModel, Field
from uuid import uuid5, NAMESPACE_URL
from decimal import Decimal

app = FastAPI(title="Mock Payment Provider")

class Payment(BaseModel):
    order_id: int = Field(gt=0)
    amount: Decimal = Field(gt=0)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/charge")
def charge(data: Payment):
    return {
        "provider_id": str(uuid5(
            NAMESPACE_URL,
            f"shop-payment-{data.order_id}"
        )),
        "status": "paid",
        "amount": data.amount
    }
