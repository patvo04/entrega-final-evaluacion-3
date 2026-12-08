from contracts import Reservation, ProductCreate
import json
from fastapi import Depends, Header, HTTPException, Query
from common import make_app, service_guard
from database import db

app = make_app("Inventory")
read_guard = service_guard("INVENTORY_SECRET")
admin_guard = service_guard("INVENTORY_ADMIN_SECRET")
stock_guard = service_guard("INVENTORY_WRITE_SECRET")








def admin_role(x_user_role: str = Header(default="")):
    if x_user_role != "admin":
        raise HTTPException(403, "Se requiere rol admin")


@app.get("/products", dependencies=[Depends(read_guard)])
def list_products(available: bool | None = None, limit: int = Query(50, ge=1, le=100),
                  offset: int = Query(0, ge=0), ids: str | None = None):
    query = "SELECT id,name,category,price,stock,image,available FROM products WHERE 1=1"
    params = []
    if available is not None:
        query += " AND available=?"
        params.append(int(available))
    if ids is not None:
        try:
            product_ids = [int(i) for i in ids.split(",")]
            if len(product_ids) > 100 or any(i <= 0 for i in product_ids):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Filtro de productos no válido") from None
        query += " AND id IN (" + ",".join("?" for _ in product_ids) + ")"
        params.extend(product_ids)
    with db("inventory.db") as conn:
        total = conn.execute("SELECT COUNT(*) FROM (" + query + ")", params).fetchone()[0]
        rows = conn.execute(query + " ORDER BY id LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
    return {"products": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@app.post("/products", dependencies=[Depends(admin_guard), Depends(admin_role)])
def create_product(prod: ProductCreate):
    with db("inventory.db", write=True) as conn:
        cur = conn.execute("INSERT INTO products (name,category,price,stock,image,available) VALUES (?,?,?,?,?,1)",
                           (prod.name, prod.category, prod.price, prod.stock, prod.image))
        return {"id": cur.lastrowid, "message": "Producto creado"}


@app.put("/products/{product_id}", dependencies=[Depends(admin_guard), Depends(admin_role)])
def update_product(product_id: int, prod: ProductCreate):
    with db("inventory.db", write=True) as conn:
        cur = conn.execute("UPDATE products SET name=?,category=?,price=?,stock=?,image=? WHERE id=?",
                           (prod.name, prod.category, prod.price, prod.stock, prod.image, product_id))
        if not cur.rowcount:
            raise HTTPException(404, "Producto no encontrado")
        return {"id": product_id, "message": "Producto actualizado"}


@app.delete("/products/{product_id}", dependencies=[Depends(admin_guard), Depends(admin_role)])
def deactivate_product(product_id: int):
    # Baja lógica: conserva los productos referenciados en el historial.
    with db("inventory.db", write=True) as conn:
        cur = conn.execute("UPDATE products SET available=0 WHERE id=?", (product_id,))
        if not cur.rowcount:
            raise HTTPException(404, "Producto no encontrado")
        return {"id": product_id, "message": "Producto retirado del catálogo"}


@app.post("/reserve-stock", dependencies=[Depends(stock_guard)])
def reserve_stock(req: Reservation):
    items = sorted([i.model_dump() for i in req.items], key=lambda i: i["product_id"])
    if len({i["product_id"] for i in items}) != len(items):
        raise HTTPException(422, "Agrupa las cantidades por producto")
    payload = json.dumps(items, sort_keys=True)
    with db("inventory.db", write=True) as conn:
        old = conn.execute("SELECT * FROM reservations WHERE reservation_key=?", (req.reservation_key,)).fetchone()
        if old:
            if old["request_json"] != payload or old["state"] != "reserved":
                raise HTTPException(409, "Reserva incompatible o liberada")
            return {"validated_items": json.loads(old["items_json"])}
        validated = []
        for item in items:
            row = conn.execute("SELECT * FROM products WHERE id=? AND available=1", (item["product_id"],)).fetchone()
            if not row:
                raise HTTPException(404, "Producto no disponible")
            if row["stock"] < item["quantity"]:
                raise HTTPException(409, "Stock insuficiente")
            conn.execute("UPDATE products SET stock=stock-? WHERE id=?", (item["quantity"], item["product_id"]))
            validated.append({**item, "product_name": row["name"], "unit_price": row["price"]})
        conn.execute("INSERT INTO reservations VALUES (?,?,?,'reserved')",
                     (req.reservation_key, payload, json.dumps(validated)))
        return {"validated_items": validated}


@app.post("/release-stock", dependencies=[Depends(stock_guard)])
def release_stock(req: Reservation):
    with db("inventory.db", write=True) as conn:
        old = conn.execute("SELECT * FROM reservations WHERE reservation_key=?", (req.reservation_key,)).fetchone()
        if old and old["state"] == "released":
            return {"status": "Stock ya restaurado"}
        if old:
            items = json.loads(old["items_json"])
        elif req.reservation_key.startswith("legacy-order-"):
            # Pedidos previos a la migración no tienen un registro de reserva.
            items = [i.model_dump() for i in req.items]
        else:
            raise HTTPException(404, "Reserva no encontrada")
        for item in items:
            conn.execute("UPDATE products SET stock=stock+? WHERE id=?", (item["quantity"], item["product_id"]))
        conn.execute("INSERT INTO reservations VALUES (?,?,?,'released') ON CONFLICT(reservation_key) DO UPDATE SET state='released'",
                     (req.reservation_key, "[]", json.dumps(items)))
    return {"status": "Stock restaurado"}
