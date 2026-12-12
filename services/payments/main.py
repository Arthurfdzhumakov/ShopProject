import httpx
from decimal import Decimal
from fastapi import FastAPI, HTTPException, Depends, Header
from pydantic import BaseModel, Field
from common import db
from services.payments.events import publish_payment
from security import current_user

app = FastAPI(title="Payment Service")

class PaymentCreate(BaseModel):
    order_id: int = Field(gt=0)

@app.get("/health")
def health():
    with db("payments_db") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return {"status": "ok"}

@app.post("/api/payments")
def pay(
    data: PaymentCreate,
    idempotency_key: str = Header(min_length=1, max_length=255),
    authorization: str = Header(),
    user=Depends(current_user)
):
    try:
        response = httpx.get(
            f"http://orders:8000/api/orders/{data.order_id}",
            headers={"Authorization": authorization},
            timeout=5
        )
    except httpx.RequestError:
        raise HTTPException(503, "Order service unavailable")

    if response.status_code != 200:
        raise HTTPException(404, "Order not found")

    order = response.json()

    with db("payments_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (data.order_id,)
            )

            cur.execute("""
                SELECT * FROM payments
                WHERE order_id = %s AND status = 'paid'
            """, (data.order_id,))
            existing = cur.fetchone()

            if existing:
                payment = existing
            else:
                if order["status"] not in ("pending", "paying"):
                    raise HTTPException(409, "Order cannot be paid")

                cur.execute("""
                    SELECT order_id FROM payments
                    WHERE idempotency_key = %s
                """, (idempotency_key,))

                if cur.fetchone():
                    raise HTTPException(409, "Payment key already used")

                try:
                    start = httpx.post(
                        f"http://orders:8000/internal/orders/{data.order_id}/start-payment",
                        timeout=5
                    )
                    start.raise_for_status()
                except httpx.HTTPStatusError:
                    raise HTTPException(409, "Order cannot be paid")
                except httpx.RequestError:
                    raise HTTPException(503, "Order service unavailable")

                try:
                    result = httpx.post(
                        "http://mock-payment:8000/charge",
                        json={
                            "order_id": data.order_id,
                            "amount": str(order["total"])
                        },
                        timeout=5
                    )
                    result.raise_for_status()
                except httpx.HTTPError:
                    raise HTTPException(503, "Payment provider unavailable")

                provider = result.json()

                cur.execute("""
                    INSERT INTO payments
                    (order_id, amount, status, provider_id, idempotency_key)
                    VALUES (%s, %s, 'paid', %s, %s)
                    RETURNING *
                """, (
                    data.order_id,
                    Decimal(str(order["total"])),
                    provider["provider_id"],
                    idempotency_key
                ))
                payment = cur.fetchone()

    try:
        result = httpx.post(
            f"http://orders:8000/internal/orders/{data.order_id}/paid",
            timeout=5
        )
        result.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Payment saved. Retry request.")

    try:
        confirmation = httpx.post(
            f"http://inventory:8000/internal/inventory/{data.order_id}/confirm",
            timeout=5
        )
        confirmation.raise_for_status()
        publish_payment(payment)
    except Exception:
        raise HTTPException(503, "Payment saved. Notification pending. Retry request.")

    return payment

@app.get("/api/payments/{order_id}")
def payment_status(
    order_id: int,
    authorization: str = Header(),
    user=Depends(current_user)
):
    try:
        response = httpx.get(
            f"http://orders:8000/api/orders/{order_id}",
            headers={"Authorization": authorization},
            timeout=5
        )
    except httpx.RequestError:
        raise HTTPException(503, "Order service unavailable")

    if response.status_code != 200:
        raise HTTPException(404, "Order not found")

    with db("payments_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM payments WHERE order_id = %s
                ORDER BY payment_id DESC LIMIT 1
            """, (order_id,))
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "Payment not found")
            return result



