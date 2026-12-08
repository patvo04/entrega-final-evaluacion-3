"""Arranque de contenedores para la demostración local."""
import json
import os
from pathlib import Path
import signal
import ssl
import subprocess
import sys
import time

import httpx

from database import init_all_databases
from run_system import SERVICES, certificate, initialize_vault

RUNTIME = Path(os.getenv("EME_RUNTIME_DIR", "/runtime"))
KEY = RUNTIME / "tls-key.pem"
CERT = RUNTIME / "tls-cert.pem"
CONFIG = RUNTIME / "service-config.json"
SERVICE_UID = 10001
VAULT_URL = os.getenv("VAULT_ADDR", "https://vault:8200")


def prepare():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    certificate(RUNTIME, ("vault", "auth", "inventory", "clients", "orders", "payments", "graphql", "gateway"))
    os.chown(KEY, 0, SERVICE_UID)
    KEY.chmod(0o640)
    data = Path(os.environ["EME_DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True)
    os.chown(data, 0, SERVICE_UID)
    data.chmod(0o2770)
    os.umask(0o007)
    init_all_databases()
    for database in data.glob("*.db"):
        os.chown(database, 0, SERVICE_UID)
        database.chmod(0o660)
    print("Persistencia inicializada: bases SQLite en el volumen data", flush=True)


def start_vault():
    CONFIG.unlink(missing_ok=True)
    config_path = RUNTIME / "vault.json"
    config_path.write_text(json.dumps({
        "storage": {"inmem": {}},
        "listener": {"tcp": {"address": "0.0.0.0:8200", "tls_cert_file": str(CERT), "tls_key_file": str(KEY)}},
        "disable_mlock": True,
        "api_addr": VAULT_URL,
        "ui": False,
    }), encoding="utf-8")
    child = subprocess.Popen(["vault", "server", f"-config={config_path}"])
    signal.signal(signal.SIGTERM, lambda *_: child.terminate() if child.poll() is None else None)
    try:
        with httpx.Client(verify=ssl.create_default_context(cafile=str(CERT)), trust_env=False, timeout=3) as client:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline and child.poll() is None:
                try:
                    if client.get(VAULT_URL + "/v1/sys/health").status_code == 501:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Vault no estuvo disponible para inicializarlo")
            values = initialize_vault(client, VAULT_URL)
        temporary = CONFIG.with_suffix(".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(values, output)
        temporary.replace(CONFIG)
        del values
        print("Vault inicializado con acceso de lectura limitado para Auth", flush=True)
        return child.wait()
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait()


def health():
    # La configuración de salud pasa el puerto explícitamente por servicio.
    port = int(sys.argv[2])
    if port == 8200 and not CONFIG.is_file():
        return 1
    path = "/v1/sys/health" if port == 8200 else "/health"
    try:
        with httpx.Client(verify=ssl.create_default_context(cafile=str(CERT)), trust_env=False, timeout=2) as client:
            return int(client.get(f"https://127.0.0.1:{port}{path}").status_code != 200)
    except httpx.RequestError:
        return 1


def start_service(module):
    _, port, names = next(service for service in SERVICES if service[0] == module)
    values = json.loads(CONFIG.read_text(encoding="utf-8"))
    env = {**os.environ, **{name: values[name] for name in names}}
    os.umask(0o007)
    os.setgroups([])
    os.setgid(SERVICE_UID)
    os.setuid(SERVICE_UID)
    os.execve(sys.executable, [sys.executable, "-m", "uvicorn", f"{module}:app",
        "--host", "0.0.0.0", "--port", str(port), "--ssl-keyfile", str(KEY),
        "--ssl-certfile", str(CERT), "--no-access-log", "--no-proxy-headers"], env)


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "prepare":
        prepare()
    elif command == "vault":
        sys.exit(start_vault())
    elif command == "health":
        sys.exit(health())
    else:
        start_service(command)
