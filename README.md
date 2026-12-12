# ShopProject

Microservice-based online computer hardware store.

## Technologies

- Python 3.12
- FastAPI
- PostgreSQL
- Docker and Docker Compose
- RabbitMQ
- JWT
- Pytest
- Swagger

## Architecture

- API Gateway
- Auth Service
- Catalog Service
- Inventory Service
- Order Service
- Payment Service
- Mock Payment Provider
- Notification Service

## Features

- User registration and authentication
- Role-based access control
- Product catalog
- Shopping cart
- Order creation
- Stock reservation
- Automatic cancellation of unpaid orders
- Mock payment processing
- Payment idempotency
- RabbitMQ notifications
- Duplicate notification protection

## Installation

Copy the environment configuration:

    Copy-Item .env.example .env

Replace example passwords and JWT secret with secure values.

Start the application:

    docker compose up -d --build

Check containers:

    docker compose ps

## API

- Gateway: http://localhost:8001
- Health: http://localhost:8001/health
- Swagger: http://localhost:8001/swagger
- RabbitMQ: http://localhost:15672

## Integration tests

    docker compose cp tests gateway:/app/
    docker compose exec -T -e BASE_URL=http://gateway:8000 gateway python -m pytest /app/tests -v

Test results: 7 passed.

Tests require seeded product ID 6 with available stock.
The purchase test creates test records and consumes one stock unit.

## Limitations

Payments are simulated.
Interrupted payments may require a retry.
Order expiration was verified separately.
The project is intended for educational purposes.

## Author

Artur Dzhumakov
Satbayev University, 2026
