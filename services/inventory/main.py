from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, Field
from common import db
from security import current_user

app = FastAPI(title="Inventory Service")

class StockUpdate(BaseModel):
    stock: int = Field(ge=0)

class Reservation(BaseModel):
    order_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)

@app.get("/health")
def health():
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return {"status": "ok"}

@app.get("/api/inventory/{product_id}")
def inventory(product_id: int):
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM inventory WHERE product_id = %s",
                (product_id,)
            )
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "Product not found")
            return result

@app.patch("/api/admin/inventory/{product_id}")
def update_stock(product_id: int, data: StockUpdate,
                 user=Depends(current_user)):
    if user["role"] not in ("admin", "warehouse"):
        raise HTTPException(403, "Access denied")

    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE inventory SET stock = %s
                WHERE product_id = %s
                RETURNING *
            """, (data.stock, product_id))
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "Product not found")
            return result

@app.post("/internal/inventory/reserve")
def reserve(data: Reservation):
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT stock FROM inventory
                WHERE product_id = %s FOR UPDATE
            """, (data.product_id,))
            stock = cur.fetchone()

            if not stock:
                raise HTTPException(404, "Product not found")

            cur.execute("""
                SELECT * FROM reservations
                WHERE order_id = %s AND product_id = %s
            """, (data.order_id, data.product_id))
            existing = cur.fetchone()

            if existing:
                if existing["quantity"] != data.quantity:
                    raise HTTPException(409, "Quantity conflict")
                return existing

            if stock["stock"] < data.quantity:
                raise HTTPException(409, "Not enough stock")

            cur.execute("""
                UPDATE inventory
                SET stock = stock - %s
                WHERE product_id = %s
            """, (data.quantity, data.product_id))

            cur.execute("""
                INSERT INTO reservations
                (order_id, product_id, quantity)
                VALUES (%s, %s, %s)
                RETURNING *
            """, (
                data.order_id,
                data.product_id,
                data.quantity
            ))
            return cur.fetchone()

class BatchReservation(BaseModel):
    order_id: int = Field(gt=0)
    items: list[Reservation] = Field(min_length=1)

@app.post("/internal/inventory/reserve-batch")
def reserve_batch(data: BatchReservation):
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            for item in sorted(data.items, key=lambda x: x.product_id):
                if item.order_id != data.order_id:
                    raise HTTPException(422, "Order ID mismatch")

                cur.execute("""
                    SELECT stock FROM inventory
                    WHERE product_id = %s FOR UPDATE
                """, (item.product_id,))
                stock = cur.fetchone()

                if not stock:
                    raise HTTPException(404, "Product not found")

                cur.execute("""
                    SELECT quantity, status FROM reservations
                    WHERE order_id = %s AND product_id = %s
                """, (data.order_id, item.product_id))
                existing = cur.fetchone()

                if existing:
                    if existing["quantity"] != item.quantity or existing["status"] != "reserved":
                        raise HTTPException(409, "Reservation conflict")
                    continue

                if stock["stock"] < item.quantity:
                    raise HTTPException(409, "Not enough stock")

                cur.execute("""
                    UPDATE inventory SET stock = stock - %s
                    WHERE product_id = %s
                """, (item.quantity, item.product_id))

                cur.execute("""
                    INSERT INTO reservations
                    (order_id, product_id, quantity)
                    VALUES (%s, %s, %s)
                """, (
                    data.order_id,
                    item.product_id,
                    item.quantity
                ))

    return {"status": "reserved", "order_id": data.order_id}

@app.post("/internal/inventory/{order_id}/confirm")
def confirm_reservation(order_id: int):
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM reservations
                WHERE order_id = %s
                FOR UPDATE
            """, (order_id,))
            items = cur.fetchall()

            if not items:
                raise HTTPException(404, "Reservation not found")

            if any(item["status"] not in ("reserved", "confirmed") for item in items):
                raise HTTPException(409, "Invalid reservation status")

            cur.execute("""
                UPDATE reservations
                SET status = 'confirmed'
                WHERE order_id = %s AND status = 'reserved'
            """, (order_id,))

    return {"order_id": order_id, "status": "confirmed"}

@app.post("/internal/inventory/{product_id}/init")
def init_inventory(product_id: int):
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO inventory (product_id, stock)
                VALUES (%s, 0)
                ON CONFLICT (product_id) DO NOTHING
            """, (product_id,))

    return {"product_id": product_id, "status": "initialized"}

@app.post("/internal/inventory/{order_id}/release")
def release_reservation(order_id: int):
    with db("inventory_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE reservations
                SET status = 'released'
                WHERE order_id = %s
                AND status = 'reserved'
                RETURNING product_id, quantity
            """, (order_id,))

            items = cur.fetchall()

            for item in sorted(items, key=lambda x: x["product_id"]):
                cur.execute("""
                    UPDATE inventory
                    SET stock = stock + %s
                    WHERE product_id = %s
                """, (
                    item["quantity"],
                    item["product_id"]
                ))

    return {
        "order_id": order_id,
        "released": len(items)
    }
