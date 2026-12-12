import httpx
from fastapi import FastAPI, HTTPException
from common import db

app = FastAPI(title="Catalog Service")

@app.get("/health")
def health():
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return {"status": "ok"}

@app.get("/api/products")
def products(search: str = "", category_id: int | None = None):
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM products
                WHERE active = TRUE
                AND name ILIKE %s
                AND (%s::int IS NULL OR category_id = %s)
                ORDER BY product_id
            """, (f"%{search}%", category_id, category_id))
            return cur.fetchall()

@app.get("/api/products/{product_id}")
def product(product_id: int):
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM products
                WHERE product_id = %s AND active = TRUE
            """, (product_id,))
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "Product not found")
            return result

@app.get("/api/categories")
def categories():
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM categories ORDER BY category_id")
            return cur.fetchall()

from fastapi import Depends
from pydantic import BaseModel, Field
from decimal import Decimal
from security import current_user

class ProductCreate(BaseModel):
    category_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)

class ProductUpdate(BaseModel):
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)

def require_admin(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admin access required")
    return user

@app.post("/api/admin/products", status_code=201)
def create_product(data: ProductCreate, user=Depends(require_admin)):
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT category_id FROM categories WHERE category_id = %s",
                (data.category_id,)
            )
            if not cur.fetchone():
                raise HTTPException(404, "Category not found")

            cur.execute("""
                INSERT INTO products
                (category_id, name, description, price)
                VALUES (%s, %s, %s, %s)
                RETURNING *
            """, (data.category_id, data.name,
                  data.description, data.price))
            product = cur.fetchone()

            try:
                response = httpx.post(
                    f"http://inventory:8000/internal/inventory/{product['product_id']}/init",
                    timeout=5
                )
                response.raise_for_status()
            except httpx.HTTPError:
                raise HTTPException(503, "Inventory unavailable")

            return product

@app.patch("/api/admin/products/{product_id}")
def update_product(product_id: int, data: ProductUpdate,
                   user=Depends(require_admin)):
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE products SET price = %s
                WHERE product_id = %s RETURNING *
            """, (data.price, product_id))
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "Product not found")
            return result

@app.delete("/api/admin/products/{product_id}")
def deactivate_product(product_id: int, user=Depends(require_admin)):
    with db("catalog_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE products SET active = false
                WHERE product_id = %s RETURNING *
            """, (product_id,))
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "Product not found")
            return result

