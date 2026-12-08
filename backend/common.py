"""Controles compartidos; nunca registrar cuerpos, tokens ni datos personales."""
import contextvars
import logging
import os
import secrets
import sqlite3
import ssl
import time
import uuid
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

correlation_id = contextvars.ContextVar("correlation_id", default="")
log = logging.getLogger("eme")
tls_context = ssl.create_default_context(cafile=os.getenv("EME_CA_FILE"))
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
# httpx registra URLs; la aplicación registra solamente servicio, método y estado.
logging.getLogger("httpx").setLevel(logging.WARNING)


def audit(event, **fields):
    details = " ".join(f"{key}={value}" for key, value in fields.items())
    log.info("event=%s correlation=%s %s", event, correlation_id.get(), details)


def required_secret(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Falta configurar {name}")
    return value


def service_guard(name):
    expected = required_secret(name)

    def check(x_service_secret: str = Header(default="")):
        allowed = secrets.compare_digest(x_service_secret.encode(), expected.encode())
        audit("service_secret_checked", guard=name, result="allowed" if allowed else "denied")
        if not allowed:
            raise HTTPException(403, "Identidad de servicio no autorizada")
    return check


def identity(value):
    try:
        result = int(value)
        if result < 1:
            raise ValueError
        return result
    except (ValueError, TypeError):
        raise HTTPException(401, "Identidad no válida") from None


async def call(method, url, *, timeout=8.0, **kwargs):
    headers = dict(kwargs.pop("headers", {}))
    headers["X-Correlation-Id"] = correlation_id.get()
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, verify=tls_context) as client:
            response = await client.request(method, url, headers=headers, **kwargs)
    except httpx.TimeoutException:
        raise HTTPException(504, "Dependencia sin respuesta; reintenta con la misma clave") from None
    except httpx.RequestError:
        raise HTTPException(503, "Dependencia no disponible; reintenta con la misma clave") from None
    if response.status_code >= 500:
        raise HTTPException(503, "Dependencia temporalmente no disponible")
    return response


def checked(response):
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", "Solicitud rechazada")
        except ValueError:
            detail = "Solicitud rechazada"
        raise HTTPException(response.status_code, detail)
    return response.json()


def make_app(title, public=False):
    app = FastAPI(title=title, docs_url="/docs" if public else None,
                  redoc_url=None, openapi_url="/openapi.json" if public else None)
    buckets = defaultdict(deque)
    window = 60

    @app.middleware("http")
    async def controls(request: Request, call_next):
        supplied = request.headers.get("x-correlation-id", "")
        try:
            cid = str(uuid.UUID(supplied))
        except ValueError:
            cid = str(uuid.uuid4())
        marker = correlation_id.set(cid)
        start = time.monotonic()
        try:
            if public and request.url.path.startswith("/api/"):
                now = time.monotonic()
                ip = request.client.host if request.client else "unknown"
                sensitive = request.url.path in ("/api/v1/login", "/api/v1/register")
                key = (ip, "credentials" if sensitive else "api")
                limit = int(os.getenv("AUTH_RATE_LIMIT" if sensitive else "API_RATE_LIMIT", "30" if sensitive else "240"))
                bucket = buckets[key]
                while bucket and bucket[0] <= now - window:
                    bucket.popleft()
                # Limita también el número de direcciones retenidas.
                if len(buckets) > 10000:
                    for stale in list(buckets):
                        if not buckets[stale] or buckets[stale][-1] <= now - window:
                            del buckets[stale]
                if len(bucket) >= limit:
                    return JSONResponse({"detail": "Límite de solicitudes excedido"}, 429,
                                        headers={"Retry-After": "60", "X-Correlation-Id": cid})
                bucket.append(now)
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 65536:
                    return JSONResponse({"detail": "Cuerpo demasiado grande"}, 413,
                                        headers={"X-Correlation-Id": cid})
                chunks.append(chunk)
            request._body = b"".join(chunks)
            response = await call_next(request)
            response.headers["X-Correlation-Id"] = cid
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["Cache-Control"] = "no-store"
            if public and request.url.path != "/docs":
                response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
            log.info("service=%s method=%s status=%s duration_ms=%.1f correlation=%s",
                     title, request.method, response.status_code,
                     (time.monotonic() - start) * 1000, cid)
            return response
        finally:
            correlation_id.reset(marker)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Pydantic puede incluir contraseñas o entradas personales en input/ctx.
        return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]}
                                        for e in exc.errors()]}, 422)

    @app.exception_handler(sqlite3.OperationalError)
    async def database_unavailable(request, exc):
        return JSONResponse({"detail": "Persistencia temporalmente no disponible"}, 503)

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        log.error("service=%s error_type=%s correlation=%s", title, type(exc).__name__, correlation_id.get())
        return JSONResponse({"detail": "Error interno controlado"}, 500)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok", "service": title}

    return app
