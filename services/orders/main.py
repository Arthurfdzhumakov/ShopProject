import httpx
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, Field
from common import db
from security import current_user

app = FastAPI(title="Order Service")

class CartItem(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)

@app.get("/health")
def health():
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return {"status": "ok"}

@app.post("/api/cart/items")
def add_item(data: CartItem, user=Depends(current_user)):
    try:
        response = httpx.get(
            f"http://catalog:8000/api/products/{data.product_id}",
            timeout=5
        )
    except httpx.RequestError:
        raise HTTPException(503, "Catalog unavailable")

    if response.status_code == 404:
        raise HTTPException(404, "Product not found")

    if response.status_code != 200:
        raise HTTPException(503, "Catalog unavailable")

    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO cart_items
                (user_id, product_id, quantity)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id, product_id)
                DO UPDATE SET quantity = EXCLUDED.quantity
                RETURNING *
            """, (
                int(user["sub"]),
                data.product_id,
                data.quantity
            ))
            return cur.fetchone()

@app.get("/api/cart")
def cart(user=Depends(current_user)):
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM cart_items
                WHERE user_id = %s
                ORDER BY item_id
            """, (int(user["sub"]),))
            return cur.fetchall()

@app.delete("/api/cart/items/{product_id}")
def remove_item(product_id: int, user=Depends(current_user)):
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM cart_items
                WHERE user_id = %s AND product_id = %s
                RETURNING item_id
            """, (int(user["sub"]), product_id))

            if not cur.fetchone():
                raise HTTPException(404, "Item not found")

    return {"status": "deleted"}

@app.get("/api/orders")
def orders(user=Depends(current_user)):
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM orders
                WHERE user_id = %s
                ORDER BY date DESC
            """, (int(user["sub"]),))
            return cur.fetchall()

from decimal import Decimal
from fastapi import Header

class OrderCreate(BaseModel):
    address: str = Field(min_length=5, max_length=500)

@app.post("/api/orders", status_code=201)
def create_order(
    data: OrderCreate,
    idempotency_key: str = Header(min_length=1, max_length=255),
    user=Depends(current_user)
):
    user_id = int(user["sub"])

    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (user_id,)
            )

            cur.execute("""
                SELECT * FROM orders
                WHERE user_id = %s AND idempotency_key = %s
            """, (user_id, idempotency_key))
            order = cur.fetchone()

            if order and order["status"] != "reserving":
                return order

            if not order:
                cur.execute("""
                    SELECT * FROM cart_items
                    WHERE user_id = %s
                    ORDER BY product_id FOR UPDATE
                """, (user_id,))
                items = cur.fetchall()

                if not items:
                    raise HTTPException(400, "Cart is empty")

                total = Decimal("0")
                details = []

                for item in items:
                    try:
                        response = httpx.get(
                            f"http://catalog:8000/api/products/{item['product_id']}",
                            timeout=5
                        )
                    except httpx.RequestError:
                        raise HTTPException(503, "Catalog unavailable")

                    if response.status_code != 200:
                        raise HTTPException(409, "Product unavailable")

                    price = Decimal(str(response.json()["price"]))
                    total += price * item["quantity"]
                    details.append((item, price))

                cur.execute("""
                    INSERT INTO orders
                    (user_id, address, status, total, idempotency_key)
                    VALUES (%s, %s, 'reserving', %s, %s)
                    RETURNING *
                """, (
                    user_id, data.address, total, idempotency_key
                ))
                order = cur.fetchone()

                for item, price in details:
                    cur.execute("""
                        INSERT INTO order_items
                        (order_id, product_id, quantity, unit_price)
                        VALUES (%s, %s, %s, %s)
                    """, (
                        order["order_id"],
                        item["product_id"],
                        item["quantity"],
                        price
                    ))

            order_id = order["order_id"]

            cur.execute("""
                SELECT order_id, product_id, quantity
                FROM order_items WHERE order_id = %s
            """, (order_id,))
            items = cur.fetchall()

    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (user_id,)
            )

            cur.execute(
                "SELECT * FROM orders WHERE order_id = %s FOR UPDATE",
                (order_id,)
            )
            order = cur.fetchone()

            if order["status"] != "reserving":
                return order

            try:
                response = httpx.post(
                    "http://inventory:8000/internal/inventory/reserve-batch",
                    json={"order_id": order_id, "items": items},
                    timeout=10
                )
            except httpx.RequestError:
                raise HTTPException(503, "Retry with the same Idempotency-Key")

            if response.status_code != 200:
                raise HTTPException(409, "Reservation failed")

            cur.execute("""
                UPDATE orders SET status = 'pending'
                WHERE order_id = %s RETURNING *
            """, (order_id,))
            result = cur.fetchone()

            for item in items:
                cur.execute("""
                    DELETE FROM cart_items
                    WHERE user_id = %s AND product_id = %s
                    AND quantity = %s
                """, (
                    user_id, item["product_id"], item["quantity"]
                ))

            return result

@app.get("/api/orders/{order_id}")
def order_details(order_id: int, user=Depends(current_user)):
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM orders
                WHERE order_id = %s AND user_id = %s
            """, (order_id, int(user["sub"])))
            order = cur.fetchone()

            if not order:
                raise HTTPException(404, "Order not found")

            cur.execute("""
                SELECT * FROM order_items WHERE order_id = %s
            """, (order_id,))
            order["items"] = cur.fetchall()
            return order

@app.post("/internal/orders/{order_id}/paid")
def mark_paid(order_id: int):
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE orders SET status = 'paid'
                WHERE order_id = %s
                AND status IN ('paying', 'paid')
                RETURNING *
            """, (order_id,))
            result = cur.fetchone()

            if not result:
                raise HTTPException(409, "Order cannot be paid")

            return result

@app.post("/internal/orders/{order_id}/start-payment")
def start_payment(order_id: int):
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE orders SET status = 'paying'
                WHERE order_id = %s
                AND status IN ('pending', 'paying')
                RETURNING *
            """, (order_id,))

            result = cur.fetchone()

            if not result:
                raise HTTPException(409, "Order cannot be paid")

            return result


import asyncio
import logging

logger = logging.getLogger("orders.expiration")

def expire_orders():
    with db("orders_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE orders
                SET status = 'cancelled'
                WHERE status = 'pending'
                AND date <= NOW() - INTERVAL '15 minutes'
            """)

            cur.execute("""
                SELECT order_id FROM orders
                WHERE status = 'cancelled'
            """)
            orders = cur.fetchall()

    for order in orders:
        order_id = order["order_id"]

        try:
            response = httpx.post(
                f"http://inventory:8000/internal/inventory/{order_id}/release",
                timeout=5
            )
            response.raise_for_status()

            if response.json()["released"] > 0:
                logger.info(
                    "Expired order %s: stock restored",
                    order_id
                )

        except httpx.HTTPError as error:
            logger.error("Release failed: %s", error)

async def expiration_worker():
    while True:
        try:
            await asyncio.to_thread(expire_orders)
        except Exception:
            logger.exception("Expiration worker error")

        await asyncio.sleep(30)

@app.on_event("startup")
async def start_expiration_worker():
    app.state.expiration_task = asyncio.create_task(
        expiration_worker()
    )

@app.on_event("shutdown")
async def stop_expiration_worker():
    app.state.expiration_task.cancel()
