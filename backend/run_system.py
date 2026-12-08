"""Arranque local reproducible con TLS, Vault e identidades efímeras por alcance."""
import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import time

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parent.parent
SECRET_NAMES = ["INVENTORY_SECRET", "INVENTORY_ADMIN_SECRET", "INVENTORY_WRITE_SECRET",
    "CLIENTS_SECRET", "CLIENTS_REGISTER_SECRET", "CLIENTS_AUTH_SECRET", "ORDERS_SECRET",
    "ORDERS_PAYMENT_SECRET", "PAYMENTS_SECRET", "GRAPHQL_SECRET", "GATEWAY_AUTH_SECRET"]
SERVICES = [("inventory_service", 9001, ["INVENTORY_SECRET", "INVENTORY_ADMIN_SECRET", "INVENTORY_WRITE_SECRET"]),
    ("clients_service", 9002, ["CLIENTS_SECRET", "CLIENTS_REGISTER_SECRET", "CLIENTS_AUTH_SECRET"]),
    ("orders_service", 9003, ["ORDERS_SECRET", "ORDERS_PAYMENT_SECRET", "INVENTORY_WRITE_SECRET", "CLIENTS_SECRET"]),
    ("payments_service", 9004, ["PAYMENTS_SECRET", "ORDERS_PAYMENT_SECRET"]),
    ("auth_service", 8001, ["VAULT_TOKEN", "GATEWAY_AUTH_SECRET"]),
    ("graphql_gateway", 8002, ["GRAPHQL_SECRET", "ORDERS_SECRET", "INVENTORY_SECRET", "CLIENTS_SECRET"]),
    ("gateway", 8080, ["GATEWAY_AUTH_SECRET"])]


def certificate(runtime, dns_names=()):
    key_path, cert_path = runtime / "tls-key.pem", runtime / "tls-cert.pem"
    if key_path.exists() and cert_path.exists():
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        if cert.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=1):
            return key_path, cert_path
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "EME Studios - desarrollo local")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
        .not_valid_after(now+timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), *map(x509.DNSName, dns_names), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True).sign(key, hashes.SHA256()))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return key_path, cert_path


def initialize_vault(client, vault_url):
    initialized = client.put(vault_url+"/v1/sys/init", json={"secret_shares": 1, "secret_threshold": 1})
    initialized.raise_for_status()
    bootstrap = initialized.json()
    client.put(vault_url+"/v1/sys/unseal", json={"key": bootstrap["keys"][0]}).raise_for_status()
    root_headers = {"X-Vault-Token": bootstrap["root_token"]}
    client.post(vault_url+"/v1/sys/mounts/secret", headers=root_headers,
                json={"type": "kv", "options": {"version": "2"}}).raise_for_status()
    values = {name: secrets.token_urlsafe(32) for name in SECRET_NAMES}
    client.post(vault_url+"/v1/secret/data/gateway", headers=root_headers,
                json={"data": {k.lower(): v for k, v in values.items() if k != "GATEWAY_AUTH_SECRET"}}).raise_for_status()
    client.put(vault_url+"/v1/sys/policies/acl/auth-read", headers=root_headers,
               json={"policy": 'path "secret/data/gateway" { capabilities = ["read"] }'}).raise_for_status()
    token_response = client.post(vault_url+"/v1/auth/token/create", headers=root_headers,
        json={"policies": ["auth-read"], "no_default_policy": True, "ttl": "24h", "renewable": False})
    token_response.raise_for_status()
    values["VAULT_TOKEN"] = token_response.json()["auth"]["client_token"]
    # El token limitado no es hijo del token raíz que se revoca.
    # revoke-self revoca hijos: se usa revoke-orphan para conservar auth-read.
    client.post(vault_url+"/v1/auth/token/revoke-orphan", headers=root_headers,
                json={"token": bootstrap["root_token"]}).raise_for_status()
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-dir", type=Path, default=ROOT / ".runtime")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "backend")
    parser.add_argument("--port-offset", type=int, default=0)
    args = parser.parse_args()
    runtime = args.runtime_dir.resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    stop_file = runtime / "stop"
    state_file = runtime / "status.json"
    lock = runtime / "running.lock"
    # Bloqueo del sistema operativo, liberado incluso al terminar abruptamente.
    lock_handle = open(lock, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            lock_handle.seek(0)
            if lock.stat().st_size == 0:
                lock_handle.write(b"0")
                lock_handle.flush()
            lock_handle.seek(0)
            msvcrt.locking(lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Ya existe una instancia en esta carpeta de ejecución", flush=True)
        return 1
    stop_file.unlink(missing_ok=True)
    children = []
    streams = []

    def state(status, **extra):
        temporary = runtime / "status.tmp"
        temporary.write_text(json.dumps({"status": status, "pid": os.getpid(), **extra}), encoding="utf-8")
        temporary.replace(state_file)

    def spawn(command, env, name, silent=False):
        stream = subprocess.DEVNULL
        if not silent:
            stream = open(runtime / f"{name}.log", "w", encoding="utf-8")
            streams.append(stream)
        child = subprocess.Popen(command, cwd=ROOT / "backend", env=env,
            stdout=stream, stderr=stream, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        children.append((name, child))
        return child

    def wait(client, url, child, accepted=(200,)):
        deadline = time.monotonic()+40
        while time.monotonic() < deadline:
            if child.poll() is not None:
                raise RuntimeError("Un componente terminó antes de estar disponible")
            try:
                if client.get(url).status_code in accepted:
                    return
            except httpx.RequestError:
                pass
            time.sleep(0.2)
        raise RuntimeError("Se agotó el plazo de inicio de un componente")

    try:
        state("starting")
        offset = args.port_offset
        for port in [8200, *[p for _, p, _ in SERVICES]]:
            with socket.socket() as probe:
                try:
                    probe.bind(("127.0.0.1", port+offset))
                except OSError:
                    raise RuntimeError(f"Puerto {port+offset} ocupado; detén la instancia anterior") from None
        key, cert = certificate(runtime)
        config = {"storage": {"inmem": {}}, "listener": {"tcp": {
            "address": f"127.0.0.1:{8200+offset}", "tls_cert_file": str(cert), "tls_key_file": str(key)}},
            "disable_mlock": True, "api_addr": f"https://127.0.0.1:{8200+offset}", "ui": False}
        config_path = runtime / "vault.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in [*SECRET_NAMES, "VAULT_TOKEN", "VAULT_DEV_ROOT_TOKEN_ID"]}
        vault_bin = os.getenv("VAULT_BIN", str(ROOT / ("vault.exe" if os.name == "nt" else "vault")))
        vault_child = spawn([vault_bin, "server", f"-config={config_path}"], env, "vault", silent=True)
        context = ssl.create_default_context(cafile=str(cert))
        with httpx.Client(verify=context, trust_env=False, timeout=5) as client:
            vault_url = f"https://127.0.0.1:{8200+offset}"
            wait(client, vault_url+"/v1/sys/health", vault_child, accepted=(501,))
            values = initialize_vault(client, vault_url)
            env.update({"EME_DATA_DIR": str(args.data_dir.resolve()), "EME_CA_FILE": str(cert),
                "VAULT_ADDR": vault_url, "PYTHONUNBUFFERED": "1",
                "AUTH_SERVICE_URL": f"https://127.0.0.1:{8001+offset}",
                "CLIENTS_SERVICE_URL": f"https://127.0.0.1:{9002+offset}"})
            for name, port in [("inventory",9001),("clients",9002),("orders",9003),("payments",9004),("graphql",8002)]:
                env[f"{name.upper()}_URL"] = f"https://127.0.0.1:{port+offset}"
            env["CORS_ORIGINS"] = f"https://127.0.0.1:{8080+offset},https://localhost:{8080+offset}"
            if args.data_dir.resolve() == ROOT / "backend":
                backup = runtime / "backups" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
                for source in args.data_dir.glob("*.db"):
                    backup.mkdir(parents=True, exist_ok=True)
                    with sqlite3.connect(source) as original, sqlite3.connect(backup / source.name) as target:
                        original.backup(target)
            subprocess.run([sys.executable, str(ROOT / "backend" / "database.py")], env=env, check=True)
            for module, port, names in SERVICES:
                child_env = {**env, **{name: values[name] for name in names}}
                child = spawn([sys.executable, "-m", "uvicorn", f"{module}:app", "--host", "127.0.0.1", "--port", str(port+offset),
                    "--ssl-keyfile", str(key), "--ssl-certfile", str(cert), "--no-access-log", "--no-proxy-headers"], child_env, module)
                wait(client, f"https://127.0.0.1:{port+offset}/health", child)
            del values
            # Comprueba el recorrido gateway -> auth -> Vault -> inventario, no solo los sockets.
            client.get(f"https://127.0.0.1:{8080+offset}/api/v1/products").raise_for_status()
            state("ready", url=f"https://127.0.0.1:{8080+offset}")
            print(f"Sistema listo: https://127.0.0.1:{8080+offset}", flush=True)
            signal.signal(signal.SIGTERM, lambda *_: stop_file.touch())
            while not stop_file.exists():
                if any(child.poll() is not None for _, child in children):
                    raise RuntimeError("Un componente se detuvo; revisa sus logs")
                time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        # Nunca imprimir respuestas Vault ni excepciones que contengan credenciales.
        message = str(exc) if isinstance(exc, RuntimeError) else f"Error de inicio ({type(exc).__name__}); revisa configuración y dependencias"
        state("error", message=message)
        print(message, flush=True)
        return 1
    finally:
        for _, child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for _, child in reversed(children):
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        for stream in streams:
            stream.close()
        if state_file.exists() and json.loads(state_file.read_text())["status"] != "error":
            state("stopped")
        lock_handle.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
