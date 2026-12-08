"""Adaptador de pago de prueba: no realiza cobros bancarios reales."""
from contracts import PaymentRequest
import hashlib
import os
import asyncio
import sqlite3
from contextlib import asynccontextmanager, suppress
from fastapi import Depends, Header, HTTPException
from common import make_app, service_guard, required_secret, identity, call, checked, audit
from database import db

app = make_app("Payments")
guard = service_guard("PAYMENTS_SECRET")
ORDERS_PAYMENT_SECRET = required_secret("ORDERS_PAYMENT_SECRET")
ORDERS_URL = os.getenv("ORDERS_URL", "http://127.0.0.1:9003")


@asynccontextmanager
async def lifespan(app):
    async def recover():
        while True:
            await asyncio.sleep(5)
            try:
                with db("payments.db") as conn:
                    rows = [dict(r) for r in conn.execute("SELECT * FROM payment_operations WHERE confirmed=0 ORDER BY id LIMIT 50")]
                    refunds = conn.execute("""
                        SELECT r.id, r.order_id, p.client_id FROM refunds r
                        JOIN payment_operations p ON p.id=r.payment_id
                        WHERE r.confirmed=0 ORDER BY r.id LIMIT 50
                    """).fetchall()
            except sqlite3.Error:
                continue
            for row in rows:
                try:
                    await process_payment(PaymentRequest(order_id=row["order_id"], idempotency_key=row["idempotency_key"]), str(row["client_id"]))
                except HTTPException as exc:
                    if exc.status_code == 409:
                        try:
                            with db("payments.db", write=True) as conn:
                                conn.execute("UPDATE payment_operations SET status='failed',confirmed=1 WHERE id=? AND status='processing'", (row["id"],))
                        except sqlite3.Error:
                            pass
                except sqlite3.Error:
                    pass
            for refund in refunds:
                try:
                    await confirm_refund(refund["id"], refund["order_id"], refund["client_id"])
                except (HTTPException, sqlite3.Error):
                    pass
    task = asyncio.create_task(recover())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app.router.lifespan_context = lifespan




class SandboxPaymentProvider:
    """Contrato idempotente de pruebas; importe e identidad provienen del servidor."""
    def authorize(self, order_id, amount, operation_key):
        if amount <= 0:
            raise HTTPException(409, "Importe de pago inválido")
        reference = hashlib.sha256(f"{order_id}:{amount}:{operation_key}".encode()).hexdigest()
        return {"status": "approved", "reference": f"sandbox-{reference}"}


provider = SandboxPaymentProvider()


@app.post("/payments/process", dependencies=[Depends(guard)])
async def process_payment(req: PaymentRequest, x_authenticated_client_id: str = Header(...)):
    client_id = identity(x_authenticated_client_id)
    headers = {"X-Service-Secret": ORDERS_PAYMENT_SECRET, "X-Authenticated-Client-Id": str(client_id)}
    order = checked(await call("GET", f"{ORDERS_URL}/internal/orders/{req.order_id}", headers=headers))
    with db("payments.db", write=True) as conn:
        same_key = conn.execute("SELECT * FROM payment_operations WHERE idempotency_key=?", (req.idempotency_key,)).fetchone()
        if same_key and (same_key["order_id"] != req.order_id or same_key["client_id"] != client_id):
            raise HTTPException(409, "Clave de pago ya utilizada para otra operación")
        existing = conn.execute("SELECT * FROM payment_operations WHERE order_id=?", (req.order_id,)).fetchone()
        if not existing:
            if order["status"] != "pending":
                raise HTTPException(409, "El pedido no está pendiente de pago")
            conn.execute("INSERT INTO payment_operations (order_id,client_id,idempotency_key,amount,status) VALUES (?,?,?,?,'processing')",
                         (req.order_id, client_id, req.idempotency_key, order["amount"]))
            existing = conn.execute("SELECT * FROM payment_operations WHERE order_id=?", (req.order_id,)).fetchone()
        operation = dict(existing)
    # El mismo pedido siempre usa la operación durable original, incluso con otra clave.
    headers["X-Payment-Key"] = operation["idempotency_key"]
    checked(await call("POST", f"{ORDERS_URL}/internal/orders/{req.order_id}/claim-payment", headers=headers))
    if operation["status"] != "approved":
        result = provider.authorize(req.order_id, operation["amount"], operation["idempotency_key"])
        with db("payments.db", write=True) as conn:
            conn.execute("UPDATE payment_operations SET status='approved',provider_reference=? WHERE id=?",
                         (result["reference"], operation["id"]))
    # Si esta confirmación falla, un reintento no vuelve a cobrar; termina la transición.
    checked(await call("POST", f"{ORDERS_URL}/internal/orders/{req.order_id}/mark-paid", headers=headers))
    with db("payments.db", write=True) as conn:
        conn.execute("UPDATE payment_operations SET confirmed=1 WHERE id=?", (operation["id"],))
    return {"payment_id": operation["id"], "order_id": req.order_id, "amount": operation["amount"],
            "status": "approved", "mode": "sandbox",
            "message": "Pago ya procesado (Idempotente)" if operation["status"] == "approved" else "Pago de prueba aprobado"}


async def confirm_refund(refund_id, order_id, client_id):
    checked(await call(
        "POST", f"{ORDERS_URL}/internal/orders/{order_id}/mark-refunded",
        headers={"X-Service-Secret": ORDERS_PAYMENT_SECRET, "X-Authenticated-Client-Id": str(client_id)},
    ))
    with db("payments.db", write=True) as conn:
        conn.execute("UPDATE refunds SET confirmed=1 WHERE id=?", (refund_id,))
    audit("refund_confirmed", refund_id=refund_id, order_id=order_id, operation="COMMIT")


@app.post("/payments/{order_id}/refund", dependencies=[Depends(guard)])
async def refund_payment(order_id: int, x_authenticated_client_id: str = Header(...)):
    client_id = identity(x_authenticated_client_id)
    order = checked(await call(
        "GET", f"{ORDERS_URL}/internal/orders/{order_id}",
        headers={"X-Service-Secret": ORDERS_PAYMENT_SECRET, "X-Authenticated-Client-Id": str(client_id)},
    ))
    if order["status"] not in ("paid", "refunded"):
        raise HTTPException(409, "Solo se pueden reembolsar pedidos pagados")
    with db("payments.db", write=True) as conn:
        payment = conn.execute("""
            SELECT id, amount FROM payment_operations
            WHERE order_id=? AND client_id=? AND status='approved' AND confirmed=1
        """, (order_id, client_id)).fetchone()
        if not payment:
            raise HTTPException(409, "El pedido no tiene un pago confirmado")
        # En la simulación, esta fila es el efecto monetario completo.
        conn.execute("""
            INSERT INTO refunds (order_id, payment_id, amount) VALUES (?, ?, ?)
            ON CONFLICT(order_id) DO NOTHING
        """, (order_id, payment["id"], payment["amount"]))
        refund = conn.execute("SELECT id, amount, confirmed FROM refunds WHERE order_id=?", (order_id,)).fetchone()
    if not refund["confirmed"]:
        await confirm_refund(refund["id"], order_id, client_id)
    return {"refund_id": refund["id"], "order_id": order_id, "amount": refund["amount"],
            "status": "refunded", "mode": "sandbox"}
