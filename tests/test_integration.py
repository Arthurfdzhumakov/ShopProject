import os
import httpx

BASE_URL = os.getenv("BASE_URL", "http://localhost:8001")


def test_health():
    response = httpx.get(f"{BASE_URL}/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert all(data["services"].values())


def test_catalog():
    response = httpx.get(f"{BASE_URL}/api/products")
    assert response.status_code == 200
    assert len(response.json()) > 0


def test_inventory():
    response = httpx.get(f"{BASE_URL}/api/inventory/6")
    assert response.status_code == 200
    assert response.json()["stock"] >= 0


def test_unauthorized_orders():
    response = httpx.get(f"{BASE_URL}/api/orders")
    assert response.status_code in (401, 403)


def test_internal_route_blocked():
    response = httpx.post(
        f"{BASE_URL}/internal/inventory/1/confirm"
    )
    assert response.status_code == 404


def test_swagger():
    response = httpx.get(f"{BASE_URL}/swagger.json")
    assert response.status_code == 200
    assert "paths" in response.json()

from uuid import uuid4


def test_full_purchase():
    unique = uuid4().hex
    email = f"test-{unique}@example.com"
    password = "TestPassword123!"

    # Registration
    response = httpx.post(
        f"{BASE_URL}/api/auth/register",
        json={
            "email": email,
            "name": "Integration Test",
            "password": password
        }
    )
    assert response.status_code == 201, response.text

    # Login
    response = httpx.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text

    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # User profile
    response = httpx.get(
        f"{BASE_URL}/api/auth/me",
        headers=headers
    )
    assert response.status_code == 200
    assert response.json()["email"] == email

    # Initial stock
    response = httpx.get(f"{BASE_URL}/api/inventory/6")
    assert response.status_code == 200
    initial_stock = response.json()["stock"]
    assert initial_stock >= 1

    # Add product to cart
    response = httpx.post(
        f"{BASE_URL}/api/cart/items",
        headers=headers,
        json={"product_id": 6, "quantity": 1}
    )
    assert response.status_code in (200, 201), response.text

    # Create order
    headers["Idempotency-Key"] = f"order-{unique}"

    response = httpx.post(
        f"{BASE_URL}/api/orders",
        headers=headers,
        json={"address": "Integration Test Address"}
    )
    assert response.status_code in (200, 201), response.text

    order = response.json()
    order_id = order["order_id"]
    assert order["status"] == "pending"

    # Check stock reservation
    response = httpx.get(f"{BASE_URL}/api/inventory/6")
    assert response.status_code == 200
    assert response.json()["stock"] == initial_stock - 1

    # Payment
    headers["Idempotency-Key"] = f"payment-{unique}"

    response = httpx.post(
        f"{BASE_URL}/api/payments",
        headers=headers,
        json={"order_id": order_id},
        timeout=30
    )
    assert response.status_code in (200, 201), response.text
    payment = response.json()
    assert payment["status"] == "paid"

    # Duplicate payment
    response = httpx.post(
        f"{BASE_URL}/api/payments",
        headers=headers,
        json={"order_id": order_id},
        timeout=30
    )
    assert response.status_code in (200, 201), response.text
    assert response.json()["payment_id"] == payment["payment_id"]

    # Final order status
    response = httpx.get(
        f"{BASE_URL}/api/orders/{order_id}",
        headers=headers
    )
    assert response.status_code == 200
    assert response.json()["status"] == "paid"

    # Stock must not decrease twice
    response = httpx.get(f"{BASE_URL}/api/inventory/6")
    assert response.status_code == 200
    assert response.json()["stock"] == initial_stock - 1
