import os
from pathlib import Path
from fastapi import Depends, HTTPException, Request, Response, Query
from contracts import LoginRequest, RegisterRequest, ProductCreate, CreateOrderRequest, CancelOrderRequest, PaymentRequest
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from common import make_app, required_secret, call, checked, audit

app = make_app("API Gateway - Eme Studios", public=True)
app.add_middleware(CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://127.0.0.1:8080,http://localhost:8080,http://127.0.0.1:5500,http://localhost:5500").split(","),
    allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    expose_headers=["X-Correlation-Id"])
security = HTTPBearer(auto_error=False)
GATEWAY_AUTH_SECRET = required_secret("GATEWAY_AUTH_SECRET")
AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://127.0.0.1:8001")
TARGETS = {name: os.getenv(f"{name.upper()}_URL", f"http://127.0.0.1:{port}")
           for name, port in (("inventory", 9001), ("clients", 9002), ("orders", 9003), ("payments", 9004), ("graphql", 8002))}


def auth_headers(token=None):
    headers = {"X-Gateway-Token": GATEWAY_AUTH_SECRET}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def verify_auth(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if credentials is None:
        raise HTTPException(401, "Bearer token requerido")
    audit("auth_requested", target="auth", route="/verify")
    response = await call("GET", f"{AUTH_SERVICE_URL}/verify", headers=auth_headers(credentials.credentials))
    audit("auth_response", target="auth", status=response.status_code)
    return checked(response)


async def public_secrets():
    audit("auth_requested", target="auth", route="/internal-secrets")
    response = await call("GET", f"{AUTH_SERVICE_URL}/internal-secrets", headers=auth_headers())
    audit("auth_response", target="auth", status=response.status_code)
    return checked(response)


def forwarded(response):
    return Response(response.content, status_code=response.status_code, media_type="application/json")


async def forward(request, target, path, secret, session=None, params=False):
    # Lista explícita de cabeceras: descarta identidad/rol/secretos aportados por el navegador.
    headers = {"Content-Type": "application/json", "X-Service-Secret": secret}
    if session:
        headers.update({"X-Authenticated-Client-Id": session["client_id"],
                        "X-Authenticated-Email": session["email"], "X-User-Role": session["role"]})
    if request.headers.get("idempotency-key"):
        headers["Idempotency-Key"] = request.headers["idempotency-key"]
    audit("gateway_forward", target=target, method=request.method, route=path)
    return forwarded(await call(request.method, f"{TARGETS[target]}{path}",
                      content=await request.body(), headers=headers,
                      params=request.query_params if params else None))


@app.post("/api/v1/login")
async def login_route(request: Request, body: LoginRequest):
    return forwarded(await call("POST", f"{AUTH_SERVICE_URL}/login", content=await request.body(),
                     headers={**auth_headers(), "Content-Type": "application/json"}))


@app.post("/api/v1/logout")
async def logout_route(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if credentials is None:
        raise HTTPException(401, "Bearer token requerido")
    return forwarded(await call("POST", f"{AUTH_SERVICE_URL}/logout", headers=auth_headers(credentials.credentials)))


@app.post("/api/v1/register")
async def register_route(request: Request, body: RegisterRequest):
    secrets = await public_secrets()
    return await forward(request, "clients", "/register", secrets["clients_register"])


@app.get("/api/v1/products")
async def public_catalog(request: Request, available: bool | None = None,
                         limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), ids: str | None = None):
    secrets = await public_secrets()
    return await forward(request, "inventory", "/products", secrets["inventory"], params=True)


@app.post("/api/v1/products")
async def admin_create(request: Request, body: ProductCreate, auth=Depends(verify_auth)):
    if auth["session"]["role"] != "admin":
        raise HTTPException(403, "Se requiere rol administrador")
    return await forward(request, "inventory", "/products", auth["service_secrets"]["inventory_admin"], auth["session"])


async def admin_forward(request, product_id, auth):
    if auth["session"]["role"] != "admin":
        raise HTTPException(403, "Se requiere rol administrador")
    return await forward(request, "inventory", f"/products/{product_id}", auth["service_secrets"]["inventory_admin"], auth["session"])


@app.put("/api/v1/products/{product_id}")
async def admin_update(product_id: int, request: Request, body: ProductCreate, auth=Depends(verify_auth)):
    return await admin_forward(request, product_id, auth)


@app.delete("/api/v1/products/{product_id}")
async def admin_remove(product_id: int, request: Request, auth=Depends(verify_auth)):
    return await admin_forward(request, product_id, auth)


@app.post("/api/v1/orders")
async def create_order(request: Request, body: CreateOrderRequest, auth=Depends(verify_auth)):
    return await forward(request, "orders", "/orders", auth["service_secrets"]["orders"], auth["session"])


@app.get("/api/v1/orders")
async def list_orders(request: Request, limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0), auth=Depends(verify_auth)):
    return await forward(request, "orders", "/orders", auth["service_secrets"]["orders"], auth["session"], params=True)


@app.get("/api/v1/orders/{order_id}")
async def get_order(order_id: int, request: Request, auth=Depends(verify_auth)):
    return await forward(request, "orders", f"/orders/{order_id}", auth["service_secrets"]["orders"], auth["session"])


@app.post("/api/v1/orders/{order_id}/cancel")
async def cancel_order(order_id: int, request: Request, body: CancelOrderRequest, auth=Depends(verify_auth)):
    return await forward(request, "orders", f"/orders/{order_id}/cancel", auth["service_secrets"]["orders"], auth["session"])


@app.post("/api/v1/payments")
async def payments_route(request: Request, body: PaymentRequest, auth=Depends(verify_auth)):
    return await forward(request, "payments", "/payments/process", auth["service_secrets"]["payments"], auth["session"])


@app.post("/api/v1/payments/{order_id}/refund")
async def refund_route(order_id: int, request: Request, auth=Depends(verify_auth)):
    return await forward(request, "payments", f"/payments/{order_id}/refund",
                         auth["service_secrets"]["payments"], auth["session"])


@app.post("/api/graphql")
async def graphql_route(request: Request, auth=Depends(verify_auth)):
    return await forward(request, "graphql", "/graphql", auth["service_secrets"]["graphql"], auth["session"])


ROOT = Path(__file__).resolve().parent.parent
app.mount("/imagenes", StaticFiles(directory=ROOT / "imagenes"), name="imagenes")


@app.get("/", include_in_schema=False)
def frontend():
    return FileResponse(ROOT / "index.html")


@app.get("/{asset}", include_in_schema=False)
def frontend_asset(asset: str):
    # Nunca montar la raíz del repositorio: contiene bases y configuración.
    if asset not in {"style.css", "funciones.js", "componente.js", "config.js"}:
        raise HTTPException(404, "Recurso no encontrado")
    return FileResponse(ROOT / asset)
