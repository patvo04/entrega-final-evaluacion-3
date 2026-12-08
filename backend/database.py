import sqlite3
import hashlib
import os
import secrets
import hmac
from contextlib import contextmanager

BASE_DIR = os.getenv("EME_DATA_DIR", os.path.dirname(os.path.abspath(__file__)))

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    iterations = 600000
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    if not encoded.startswith("pbkdf2_sha256$"):
        # Compatibilidad con las bases existentes; se actualiza al iniciar sesión.
        legacy = hashlib.pbkdf2_hmac('sha256', password.encode(), b'eme_studios_salt_2026', 100000).hex()
        return hmac.compare_digest(legacy, encoded)
    _, iterations, salt, digest = encoded.split("$")
    actual = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(iterations)).hex()
    return hmac.compare_digest(actual, digest)

def get_db_connection(db_name: str):
    os.makedirs(BASE_DIR, exist_ok=True)
    conn = sqlite3.connect(os.path.join(BASE_DIR, db_name), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db(name, write=False):
    conn = get_db_connection(name)
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def add_column(conn, table, name, definition):
    if name not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

def init_all_databases():
    conn = get_db_connection("inventory.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price INTEGER NOT NULL,
            stock INTEGER NOT NULL,
            image TEXT NOT NULL,
            available BOOLEAN NOT NULL DEFAULT 1
        )
    """)
    if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        productos_iniciales = [
            ("Vintage Graphic Tee", "Poleras", 60990, 15, "imagenes/Vintage graphic tee.jpg", 1),
            ("Cargo Pants Olive", "Pantalones", 110990, 8, "imagenes/cargo pants olive.jpg", 1),
            ("Hoodie Night's Over", "Polerones", 85000, 12, "imagenes/hodie black.jpg", 1),
            ("Beanie Graphic", "Accesorios", 92990, 5, "imagenes/Beanie Graphic Tee.jpg", 1)
        ]
        conn.executemany(
            "INSERT INTO products (name, category, price, stock, image, available) VALUES (?, ?, ?, ?, ?, ?)",
            productos_iniciales
        )
    conn.commit()
    conn.close()

    conn = get_db_connection("clients.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            run TEXT NOT NULL,
            address TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'cliente'
        )
    """)
    if conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 0:
        clientes_iniciales = [
            ("admin@emestudios.com", hash_password("admin123"), "Admin Eme Studios", "11.111.111-1", "Av. Providencia 1234, Santiago", "admin"),
            ("cliente@unab.cl", hash_password("cliente123"), "Patricio Alvarez", "20.222.333-4", "San Miguel, Santiago", "cliente")
        ]
        conn.executemany(
            "INSERT INTO clients (email, password_hash, full_name, run, address, role) VALUES (?, ?, ?, ?, ?, ?)",
            clientes_iniciales
        )
    conn.commit()
    conn.close()

    conn = get_db_connection("orders.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            client_email TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            total INTEGER NOT NULL,
            shipping_address TEXT NOT NULL,
            cancel_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price INTEGER NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id)
        )
    """)
    conn.commit()
    conn.close()

    conn = get_db_connection("payments.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            idempotency_key TEXT UNIQUE NOT NULL,
            amount INTEGER NOT NULL,
            status TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

    migrate_databases()


def migrate_databases():
    with db("inventory.db", write=True) as conn:
        # Corrige únicamente las referencias antiguas a archivos que nunca existieron.
        # No altera precios, stock, IDs, disponibilidad ni el historial de pedidos.
        image_updates = [
            ("imagenes/polera1.jpg", "imagenes/Vintage graphic tee.jpg", "Roots Shadow Oversized Tee", "Vintage Graphic Tee", "Poleras"),
            ("imagenes/pantalon1.jpg", "imagenes/cargo pants olive.jpg", "Jammies Je T'aime Sky", "Cargo Pants Olive", "Pantalones"),
            ("imagenes/hoodie1.jpg", "imagenes/hodie black.jpg", "Hoodie Night's Over", "Hoodie Night's Over", "Polerones"),
            ("imagenes/knit1.jpg", "imagenes/Beanie Graphic Tee.jpg", "heavyweight Boxy Knit", "Beanie Graphic", "Accesorios")
        ]
        for old_image, image, old_name, name, category in image_updates:
            conn.execute("""UPDATE products SET image=?,
                name=CASE WHEN name=? THEN ? ELSE name END,
                category=CASE WHEN name=? THEN ? ELSE category END WHERE image=?""",
                (image, old_name, name, old_name, category, old_image))
        conn.execute("""CREATE TABLE IF NOT EXISTS reservations (
            reservation_key TEXT PRIMARY KEY, request_json TEXT NOT NULL,
            items_json TEXT NOT NULL, state TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS catalog_revisions (
            revision TEXT PRIMARY KEY
        )""")
        catalog_updates = {
            "coleccion-u3-v1": [
                ('Polera Oversize Blanca', 'Poleras', 19990, 12, 'imagenes/coleccion/prenda-01.webp', 1),
                ('Polera Negra Lavada', 'Poleras', 22990, 12, 'imagenes/coleccion/prenda-02.webp', 1),
                ('Polera Verde Salvia', 'Poleras', 19990, 12, 'imagenes/coleccion/prenda-03.webp', 1),
                ('Polera Rugby Burdeo', 'Poleras', 27990, 12, 'imagenes/coleccion/prenda-04.webp', 1),
                ('Hoodie Gris Jaspeado', 'Polerones', 36990, 12, 'imagenes/coleccion/prenda-05.webp', 1),
                ('Hoodie Cierre Marino', 'Polerones', 42990, 12, 'imagenes/coleccion/prenda-06.webp', 1),
                ('Polerón Cuello Redondo Café', 'Polerones', 32990, 12, 'imagenes/coleccion/prenda-07.webp', 1),
                ('Hoodie Crema', 'Polerones', 36990, 12, 'imagenes/coleccion/prenda-08.webp', 1),
                ('Cargo Arena', 'Pantalones', 43990, 12, 'imagenes/coleccion/prenda-09.webp', 1),
                ('Jeans Wide Leg Negro', 'Pantalones', 45990, 12, 'imagenes/coleccion/prenda-10.webp', 1),
                ('Jeans Recto Azul', 'Pantalones', 45990, 12, 'imagenes/coleccion/prenda-11.webp', 1),
                ('Short Cargo Oliva', 'Shorts', 29990, 12, 'imagenes/coleccion/prenda-12.webp', 1),
                ('Chaqueta Bomber Negra', 'Chaquetas', 54990, 12, 'imagenes/coleccion/prenda-13.webp', 1),
                ('Chaqueta Denim Azul', 'Chaquetas', 49990, 12, 'imagenes/coleccion/prenda-14.webp', 1),
                ('Gorra Azul Marino', 'Accesorios', 14990, 12, 'imagenes/coleccion/prenda-15.webp', 1),
                ('Gorro Tejido Terracota', 'Accesorios', 12990, 12, 'imagenes/coleccion/prenda-16.webp', 1),
            ],
            "coleccion-u3-v2": [
                ('Chaqueta Workwear Arena', 'Chaquetas', 48990, 12, 'imagenes/coleccion/prenda-17.webp', 1),
                ('Polera Oversize Celeste', 'Poleras', 20990, 12, 'imagenes/coleccion/prenda-18.webp', 1),
                ('Jogger Grafito', 'Pantalones', 33990, 12, 'imagenes/coleccion/prenda-19.webp', 1),
                ('Polerón Verde Bosque', 'Polerones', 35990, 12, 'imagenes/coleccion/prenda-20.webp', 1),
            ],
        }
        for revision, products in catalog_updates.items():
            applied = conn.execute(
                "INSERT OR IGNORE INTO catalog_revisions (revision) VALUES (?)", (revision,)
            )
            if applied.rowcount:
                conn.executemany(
                    """INSERT INTO products (name, category, price, stock, image, available)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    products,
                )
    with db("orders.db", write=True) as conn:
        add_column(conn, "orders", "request_key", "TEXT")
        add_column(conn, "orders", "request_json", "TEXT")
        add_column(conn, "orders", "reservation_key", "TEXT")
        add_column(conn, "orders", "payment_key", "TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS order_request ON orders(client_id, request_key)")
    with db("payments.db", write=True) as conn:
        add_column(conn, "payments", "client_id", "INTEGER")
        add_column(conn, "payments", "provider_reference", "TEXT")
        # Una tabla de operaciones separada conserva sin borrar los pagos antiguos.
        conn.execute("""CREATE TABLE IF NOT EXISTS payment_operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER UNIQUE NOT NULL,
            client_id INTEGER NOT NULL, idempotency_key TEXT UNIQUE NOT NULL,
            amount INTEGER NOT NULL, status TEXT NOT NULL,
            provider_reference TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        add_column(conn, "payment_operations", "confirmed", "INTEGER NOT NULL DEFAULT 0")
        conn.execute("""CREATE TABLE IF NOT EXISTS refunds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL UNIQUE,
            payment_id INTEGER NOT NULL UNIQUE REFERENCES payment_operations(id),
            amount INTEGER NOT NULL CHECK (amount > 0),
            confirmed INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
    with db("auth.db", write=True) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, user_json TEXT NOT NULL,
            expires_at INTEGER NOT NULL)""")


if __name__ == "__main__":
    init_all_databases()
