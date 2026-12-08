"""Pruebas de integración con Vault y siete procesos reales sobre datos aislados."""
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import time
import uuid
import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def system():
    run = ROOT / ".test-runs" / uuid.uuid4().hex
    runtime, data = run / "runtime", run / "data"
    runtime.mkdir(parents=True)
    offset = None
    for candidate in range(12000, 20000, 100):
        probes = []
        try:
            for port in (8080,8200,8001,8002,9001,9002,9003,9004):
                probe = socket.socket()
                probes.append(probe)
                probe.bind(("127.0.0.1", port+candidate))
            offset = candidate
            break
        except OSError:
            pass
        finally:
            for probe in probes:
                probe.close()
    assert offset is not None, "No hay puertos disponibles para pruebas"
    with open(run / "supervisor.log", "w", encoding="utf-8") as output:
        process = subprocess.Popen([sys.executable, str(ROOT / "backend" / "run_system.py"),
            "--runtime-dir", str(runtime), "--data-dir", str(data), "--port-offset", str(offset)],
            stdout=output, stderr=output, cwd=ROOT)
        try:
            deadline = time.monotonic()+100
            while time.monotonic() < deadline:
                state = json.loads((runtime / "status.json").read_text()) if (runtime / "status.json").exists() else {}
                if state.get("status") == "ready":
                    break
                if process.poll() is not None or state.get("status") == "error":
                    pytest.fail(f"Arranque fallido: {state}; logs en {run}")
                time.sleep(0.25)
            else:
                pytest.fail(f"Timeout de arranque: {run}")
            context = ssl.create_default_context(cafile=str(runtime / "tls-cert.pem"))
            with httpx.Client(base_url=state["url"], verify=context, trust_env=False, timeout=20) as client:
                yield {"client": client, "runtime": runtime, "data": data, "offset": offset, "context": context, "pid": process.pid}
        finally:
            (runtime / "stop").touch()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=15)


@pytest.fixture(scope="session")
def client(system):
    return system["client"]


@pytest.fixture(scope="session")
def tokens(client):
    headers = {}
    for name, email, password in [("admin", "admin@emestudios.com", "admin123"), ("cliente", "cliente@unab.cl", "cliente123")]:
        response = client.post("/api/v1/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        headers[name] = {"Authorization": "Bearer " + response.json()["token"]}
    response = client.post("/api/v1/register", json={"email": "otro@pruebas.cl", "password": "prueba123",
        "full_name": "Otro Cliente", "run": "19.888.777-6", "address": "Dirección ficticia 123"})
    assert response.status_code == 200
    response = client.post("/api/v1/login", json={"email":"otro@pruebas.cl", "password":"prueba123"})
    headers["otro"] = {"Authorization": "Bearer " + response.json()["token"]}
    return headers


@pytest.fixture
def product(client, tokens):
    data = {"name": "Prenda O'Brien <prueba>", "category":"Poleras", "price":12345, "stock":20, "image":"imagenes/Vintage graphic tee.jpg"}
    response = client.post("/api/v1/products", headers=tokens["admin"], json=data)
    assert response.status_code == 200, response.text
    return {"id":response.json()["id"], **data}


@pytest.fixture
def order(client, tokens, product):
    response = client.post("/api/v1/orders", headers=tokens["cliente"], json={"items":[{"product_id":product["id"],"quantity":1}]})
    assert response.status_code == 200, response.text
    return response.json()["order_id"]
