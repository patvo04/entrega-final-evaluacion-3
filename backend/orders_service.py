from contracts import CreateOrderRequest, CancelOrderRequest
import json
import os
import uuid
import asyncio
import sqlite3
from contextlib import asynccontextmanager, suppress
from fastapi import Depends, Header, HTTPException, Query
from common import make_app, service_guard, required_secret, identity, call, checked, audit
from database import db

app = make_app("Orders")
guard = service_guard("ORDERS_SECRET")
payment_guard = service_guard("ORDERS_PAYMENT_SECRET")
INVENTORY_SECRET = required_secret("INVENTORY_WRITE_SECRET")
CLIENTS_SECRET = required_secret("CLIENTS_SECRET")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://127.0.0.1:9001")
CLIENTS_URL = os.getenv("CLIENTS_URL", "http://127.0.0.1:9002")


@asynccontextmanager
async def lifespan(app):
    async def recover():
        while True:
            await asyncio.sleep(5)
            try:
                with db("orders.db") as conn:
                    rows = [dict(r) for r in conn.execute("SELECT * FROM orders WHERE status IN ('creating','cancelling') ORDER BY id LIMIT 50")]
            except sqlite3.Error:
                continue
            for row in rows:
                try:
                    if row["status"] == "creating":
                        await create_order(CreateOrderRequest(items=json.loads(row["request_json"])),
                            str(row["client_id"]), row["client_email"], row["request_key"])
                    else:
                        await cancel_order(row["id"], CancelOrderRequest(reason=row["cancel_reason"]), str(row["client_id"]), "cliente")
                except (HTTPException, OSError, sqlite3.Error):
                    pass  # Se conserva la intención durable y se reintenta sin duplicar efectos.
    task = asyncio.create_task(recover())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app.router.lifespan_context = lifespan


def authorized(conn, order_id, client_id, role="cliente"):
    row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Pedido no encontrado")
    if role != "admin" and row["client_id"] != identity(client_id):
        raise HTTPException(403, "El pedido no te pertenece")
    return row


def representation(conn, row):
    keys = ("id", "status", "total", "shipping_address", "cancel_reason", "created_at", "client_email")
    result = {k: row[k] for k in keys}
    result["items"] = [dict(i) for i in conn.execute(
        "SELECT product_id,product_name,quantity,unit_price FROM order_items WHERE order_id=?", (row["id"],))]
    return result


@app.post("/orders", dependencies=[Depends(guard)])
async def create_order(req: CreateOrderRequest, x_authenticated_client_id: str = Header(...),
                       x_authenticated_email: str = Header(...),
                       idempotency_key: str | None = Header(default=None, max_length=120)):
    client_id = identity(x_authenticated_client_id)
    key = idempotency_key or str(uuid.uuid4())
    payload = json.dumps(sorted([i.model_dump() for i in req.items], key=lambda i: i["product_id"]), sort_keys=True)
    profile = checked(await call("GET", f"{CLIENTS_URL}/me", headers={
        "X-Service-Secret": CLIENTS_SECRET, "X-Authenticated-Client-Id": str(client_id)}))
    with db("orders.db", write=True) as conn:
        old = conn.execute("SELECT * FROM orders WHERE client_id=? AND request_key=?", (client_id, key)).fetchone()
        if old:
            if old["request_json"] != payload:
                raise HTTPException(409, "Clave reutilizada con otro pedido")
            if old["status"] != "creating":
                if old["status"] == "failed":
                    raise HTTPException(409, "El intento anterior falló; usa una nueva clave")
                return {"order_id": old["id"], "status": old["status"], "total": old["total"]}
            order_id, reservation_key = old["id"], old["reservation_key"]
        else:
            reservation_key = str(uuid.uuid4())
            cur = conn.execute("""INSERT INTO orders
                (client_id,client_email,status,total,shipping_address,request_key,request_json,reservation_key)
                VALUES (?,?,'creating',0,?,?,?,?)""",
                (client_id, profile["email"], profile["address"], key, payload, reservation_key))
            order_id = cur.lastrowid
    # La intención ya es durable: ante timeout puede retomarse usando la misma clave.
    try:
        reserved = checked(await call("POST", f"{INVENTORY_URL}/reserve-stock",
                          json={"reservation_key": reservation_key, "items": json.loads(payload)},
                          headers={"X-Service-Secret": INVENTORY_SECRET}))
    except HTTPException as exc:
        if exc.status_code < 500:
            with db("orders.db", write=True) as conn:
                conn.execute("UPDATE orders SET status='failed' WHERE id=? AND status='creating'", (order_id,))
        raise
    items = reserved["validated_items"]
    total = sum(i["unit_price"] * i["quantity"] for i in items)
    with db("orders.db", write=True) as conn:
        row = conn.execute("SELECT status FROM orders WHERE id=?", (order_id,)).fetchone()
        updated = row["status"] == "creating"
        if updated:
            for item in items:
                conn.execute("INSERT INTO order_items (order_id,product_id,product_name,quantity,unit_price) VALUES (?,?,?,?,?)",
                             (order_id, item["product_id"], item["product_name"], item["quantity"], item["unit_price"]))
            conn.execute("UPDATE orders SET status='pending',total=? WHERE id=?", (total, order_id))
        row = conn.execute("SELECT status,total FROM orders WHERE id=?", (order_id,)).fetchone()
    if updated:
        audit("order_persisted", database="orders.db", operation="COMMIT", order_id=order_id, status=row["status"])
    return {"order_id": order_id, "status": row["status"], "total": row["total"]}


@app.get("/orders", dependencies=[Depends(guard)])
def list_orders(x_authenticated_client_id: str = Header(...), x_user_role: str = Header(default="cliente"),
                limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    client_id = identity(x_authenticated_client_id)
    where, args = ("", []) if x_user_role == "admin" else (" WHERE client_id=?", [client_id])
    with db("orders.db") as conn:
        total = conn.execute("SELECT COUNT(*) FROM orders" + where, args).fetchone()[0]
        rows = conn.execute("SELECT * FROM orders" + where + " ORDER BY id DESC LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        orders = [representation(conn, row) for row in rows]
    audit("orders_read", database="orders.db", table="orders", operation="SELECT", rows=len(orders))
    return {"orders": orders, "total": total, "limit": limit, "offset": offset}


@app.get("/orders/{order_id}", dependencies=[Depends(guard)])
def get_order(order_id: int, x_authenticated_client_id: str = Header(...), x_user_role: str = Header(default="cliente")):
    with db("orders.db") as conn:
        return representation(conn, authorized(conn, order_id, x_authenticated_client_id, x_user_role))


@app.post("/orders/{order_id}/cancel", dependencies=[Depends(guard)])
async def cancel_order(order_id: int, req: CancelOrderRequest, x_authenticated_client_id: str = Header(...),
                       x_user_role: str = Header(default="cliente")):
    with db("orders.db", write=True) as conn:
        row = authorized(conn, order_id, x_authenticated_client_id, x_user_role)
        if row["status"] == "cancelled":
            return {"order_id": order_id, "status": "cancelled", "cancel_reason": row["cancel_reason"]}
        if row["status"] not in ("pending", "cancelling"):
            raise HTTPException(409, "Solo se anulan pedidos pendientes sin pago iniciado")
        conn.execute("UPDATE orders SET status='cancelling',cancel_reason=? WHERE id=?", (req.reason, order_id))
        items = [dict(i) for i in conn.execute("SELECT product_id,quantity FROM order_items WHERE order_id=?", (order_id,))]
        reservation_key = row["reservation_key"] or f"legacy-order-{order_id}"
    checked(await call("POST", f"{INVENTORY_URL}/release-stock",
                       json={"reservation_key": reservation_key, "items": items},
                       headers={"X-Service-Secret": INVENTORY_SECRET}))
    with db("orders.db", write=True) as conn:
        conn.execute("UPDATE orders SET status='cancelled' WHERE id=? AND status='cancelling'", (order_id,))
    return {"order_id": order_id, "status": "cancelled", "cancel_reason": req.reason}


@app.get("/internal/orders/{order_id}", dependencies=[Depends(payment_guard)])
def payment_order(order_id: int, x_authenticated_client_id: str = Header(...)):
    with db("orders.db") as conn:
        row = authorized(conn, order_id, x_authenticated_client_id)
        return {"order_id": row["id"], "status": row["status"], "amount": row["total"]}


@app.post("/internal/orders/{order_id}/claim-payment", dependencies=[Depends(payment_guard)])
def claim_payment(order_id: int, x_authenticated_client_id: str = Header(...), x_payment_key: str = Header(...)):
    with db("orders.db", write=True) as conn:
        row = authorized(conn, order_id, x_authenticated_client_id)
        if row["status"] == "pending":
            conn.execute("UPDATE orders SET status='payment_pending',payment_key=? WHERE id=?", (x_payment_key, order_id))
        elif row["status"] not in ("payment_pending", "paid") or row["payment_key"] != x_payment_key:
            raise HTTPException(409, "El estado del pedido no permite este pago")
        return {"order_id": order_id, "amount": row["total"]}


@app.post("/internal/orders/{order_id}/mark-paid", dependencies=[Depends(payment_guard)])
def mark_order_paid(order_id: int, x_authenticated_client_id: str = Header(...), x_payment_key: str = Header(...)):
    with db("orders.db", write=True) as conn:
        row = authorized(conn, order_id, x_authenticated_client_id)
        if row["status"] not in ("payment_pending", "paid") or row["payment_key"] != x_payment_key:
            raise HTTPException(409, "Transición de pago no permitida")
        conn.execute("UPDATE orders SET status='paid' WHERE id=?", (order_id,))
        return {"order_id": order_id, "status": "paid", "amount": row["total"]}


@app.post("/internal/orders/{order_id}/mark-refunded", dependencies=[Depends(payment_guard)])
def mark_order_refunded(order_id: int, x_authenticated_client_id: str = Header(...)):
    with db("orders.db", write=True) as conn:
        row = authorized(conn, order_id, x_authenticated_client_id)
        if row["status"] not in ("paid", "refunded"):
            raise HTTPException(409, "Solo se pueden reembolsar pedidos pagados")
        conn.execute("UPDATE orders SET status='refunded' WHERE id=? AND status='paid'", (order_id,))
    audit("order_refunded", order_id=order_id, operation="COMMIT")
    return {"order_id": order_id, "status": "refunded"}
