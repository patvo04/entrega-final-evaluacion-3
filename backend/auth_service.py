from contracts import LoginRequest
import hashlib
import json
import os
import secrets
import time
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from common import make_app, required_secret, call, checked, audit
from database import db

app = make_app("Auth")
security = HTTPBearer(auto_error=False)
VAULT_ADDR = os.getenv("VAULT_ADDR", "http://127.0.0.1:8200")
VAULT_TOKEN = required_secret("VAULT_TOKEN")
GATEWAY_AUTH_SECRET = required_secret("GATEWAY_AUTH_SECRET")
CLIENTS_SERVICE_URL = os.getenv("CLIENTS_SERVICE_URL", "http://127.0.0.1:9002")
SESSION_TTL = int(os.getenv("SESSION_TTL_SECONDS", "1800"))




def gateway_only(x_gateway_token: str = Header(default="")):
    if not secrets.compare_digest(x_gateway_token, GATEWAY_AUTH_SECRET):
        raise HTTPException(403, "Identidad de gateway requerida")


async def fetch_vault_secrets():
    audit("vault_requested", target="vault")
    response = await call("GET", f"{VAULT_ADDR}/v1/secret/data/gateway", headers={"X-Vault-Token": VAULT_TOKEN})
    audit("vault_response", status=response.status_code)
    if response.status_code != 200:
        raise HTTPException(503, "Gestor de secretos no disponible")
    return response.json()["data"]["data"]


def session_for(credentials):
    if credentials is None:
        raise HTTPException(401, "Bearer token requerido")
    digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    with db("auth.db", write=True) as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        row = conn.execute("SELECT user_json FROM sessions WHERE token_hash=?", (digest,)).fetchone()
    if not row:
        raise HTTPException(401, "Sesión inválida o expirada")
    return digest, json.loads(row["user_json"])


@app.post("/login", dependencies=[Depends(gateway_only)])
async def login(req: LoginRequest):
    vault = await fetch_vault_secrets()
    user = checked(await call("POST", f"{CLIENTS_SERVICE_URL}/internal/verify-credentials",
                   json=req.model_dump(), headers={"X-Service-Secret": vault["clients_auth_secret"]}))
    token = secrets.token_urlsafe(32)
    session = {"client_id": str(user["id"]), **{k: user[k] for k in ("email", "role", "full_name")}}
    expires_at = int(time.time()) + SESSION_TTL
    with db("auth.db", write=True) as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        conn.execute("INSERT INTO sessions VALUES (?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), json.dumps(session), expires_at))
    return {"token": token, "user": session, "expires_at": expires_at}


@app.get("/verify", dependencies=[Depends(gateway_only)])
async def verify(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        _, session = session_for(credentials)
    except HTTPException:
        audit("session_checked", result="denied")
        raise
    audit("session_checked", result="allowed")
    vault = await fetch_vault_secrets()
    names = ["inventory", "inventory_admin", "clients_register", "orders", "payments", "graphql"]
    return {"session": session, "service_secrets": {name: vault[f"{name}_secret"] for name in names}}


@app.post("/logout", dependencies=[Depends(gateway_only)])
def logout(credentials: HTTPAuthorizationCredentials = Depends(security)):
    digest, _ = session_for(credentials)
    with db("auth.db", write=True) as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (digest,))
    return {"message": "Sesión revocada"}


@app.get("/internal-secrets", dependencies=[Depends(gateway_only)])
async def public_route_secrets():
    vault = await fetch_vault_secrets()
    return {name: vault[f"{name}_secret"] for name in ("inventory", "clients_register")}
