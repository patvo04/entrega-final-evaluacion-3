from contracts import Credentials, RegisterRequest
import sqlite3
from fastapi import Depends, Header, HTTPException
from common import make_app, service_guard, identity
from database import db, hash_password, verify_password

app = make_app("Clients")
read_guard = service_guard("CLIENTS_SECRET")
register_guard = service_guard("CLIENTS_REGISTER_SECRET")
auth_guard = service_guard("CLIENTS_AUTH_SECRET")






@app.post("/internal/verify-credentials", dependencies=[Depends(auth_guard)])
def verify_credentials(req: Credentials):
    with db("clients.db", write=True) as conn:
        row = conn.execute("SELECT * FROM clients WHERE email = ?", (req.email,)).fetchone()
        encoded = row["password_hash"] if row else hash_password("dummy-credential")
        valid = verify_password(req.password, encoded)
        if not row or not valid:
            raise HTTPException(401, "Credenciales incorrectas")
        if not encoded.startswith("pbkdf2_sha256$"):
            conn.execute("UPDATE clients SET password_hash=? WHERE id=?", (hash_password(req.password), row["id"]))
        return {k: row[k] for k in ("id", "email", "full_name", "role")}


@app.post("/register", dependencies=[Depends(register_guard)])
def register_client(req: RegisterRequest):
    try:
        with db("clients.db", write=True) as conn:
            cur = conn.execute("""INSERT INTO clients
                (email,password_hash,full_name,run,address,role) VALUES (?,?,?,?,?,'cliente')""",
                (req.email, hash_password(req.password), req.full_name, req.run, req.address))
            return {"id": cur.lastrowid, "email": req.email, "message": "Cliente registrado"}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "El correo ya está registrado") from None


@app.get("/me", dependencies=[Depends(read_guard)])
def get_my_profile(x_authenticated_client_id: str = Header(...)):
    with db("clients.db") as conn:
        row = conn.execute("SELECT id,email,full_name,run,address,role FROM clients WHERE id=?",
                           (identity(x_authenticated_client_id),)).fetchone()
        if not row:
            raise HTTPException(404, "Cliente no encontrado")
        return dict(row)
