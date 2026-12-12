import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response

app = FastAPI(title="Online Shop API Gateway")

SERVICES = {
    "auth": "http://auth:8000",
    "products": "http://catalog:8000",
    "categories": "http://catalog:8000",
    "cart": "http://orders:8000",
    "orders": "http://orders:8000",
    "inventory": "http://inventory:8000",
    "payments": "http://payments:8000"
}

@app.get("/")
def home():
    return {
        "project": "Online Shop",
        "status": "running",
        "services": list(SERVICES.keys())
    }

@app.get("/health")
async def health():
    results = {}
    async with httpx.AsyncClient(timeout=5) as client:
        for url in sorted(set(SERVICES.values())):
            name = url.split("//")[1].split(":")[0]
            try:
                response = await client.get(url + "/health")
                results[name] = response.status_code == 200
            except httpx.RequestError:
                results[name] = False
    return {
        "status": "ok" if all(results.values()) else "degraded",
        "services": results
    }

@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False
)
async def proxy(path: str, request: Request):
    parts = path.split("/")
    service = parts[0]

    if service == "admin" and len(parts) > 1:
        service = parts[1]

    target = SERVICES.get(service)

    if not target:
        raise HTTPException(404, "Service not found")

    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() in (
            "authorization",
            "content-type",
            "idempotency-key",
            "accept"
        )
    }

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            result = await client.request(
                request.method,
                target + "/api/" + path,
                params=request.query_params,
                content=await request.body(),
                headers=headers
            )
    except httpx.RequestError:
        raise HTTPException(503, "Service unavailable")

    return Response(
        content=result.content,
        status_code=result.status_code,
        media_type=result.headers.get("content-type")
    )

from fastapi.responses import JSONResponse

@app.get("/swagger.json", include_in_schema=False)
async def combined_openapi():
    schema = {
        "openapi": "3.1.0",
        "info": {
            "title": "Online Shop API",
            "version": "1.0.0",
            "description": "Microservices online shop"
        },
        "paths": {},
        "components": {
            "schemas": {},
            "securitySchemes": {}
        }
    }

    async with httpx.AsyncClient(timeout=10) as client:
        for url in sorted(set(SERVICES.values())):
            try:
                response = await client.get(url + "/openapi.json")
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPError:
                raise HTTPException(503, "API documentation unavailable")

            for path, methods in data.get("paths", {}).items():
                if path.startswith("/api/"):
                    schema["paths"][path] = methods

            for key in ("schemas", "securitySchemes"):
                schema["components"][key].update(
                    data.get("components", {}).get(key, {})
                )

    return JSONResponse(schema)

from fastapi.openapi.docs import get_swagger_ui_html

@app.get("/swagger", include_in_schema=False)
def swagger():
    return get_swagger_ui_html(
        openapi_url="/swagger.json",
        title="Online Shop API"
    )
