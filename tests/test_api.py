import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config, llm, ocr, worker
from app.api import app
from tests.test_parser import RECEIPT


@pytest.fixture
def client(conn, monkeypatch):
    def offline(*_):
        raise llm.LLMUnavailable("offline")

    monkeypatch.setattr(llm, "ask", offline)
    with TestClient(app) as test_client:
        yield test_client


def png(color="white"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), color).save(buffer, "PNG")
    return {"file": ("receipt.png", buffer.getvalue(), "image/png")}


def test_upload_is_idempotent(client):
    first = client.post("/uploads", files=png()).json()
    second = client.post("/uploads", files=png()).json()
    assert second == {"upload_id": first["upload_id"], "duplicate": True}
    assert len(client.get("/jobs").json()) == 1


def test_rejects_non_images(client):
    response = client.post("/uploads", files={"file": ("a.png", b"nope", "image/png")})
    assert response.status_code == 415


def test_end_to_end_and_category_learning(client, conn, monkeypatch):
    lines = [line.replace("General Store", "Traders").replace(".store", "") for line in RECEIPT]
    monkeypatch.setattr(ocr, "read", lambda _: (lines, 0.98))
    client.post("/uploads", files=png())
    worker.run_once(conn)
    txn = client.get("/transactions").json()[0]
    assert txn["category"] == "Other"

    client.patch(f"/transactions/{txn['id']}", json={"status": "ok", "category": "Groceries"})
    summary = client.get("/summary", params={"month": "2026-11"}).json()
    assert summary["by_category"] == {"Groceries": 124050}

    lines[lines.index("431287650912")] = "431287650999"
    client.post("/uploads", files=png("black"))
    worker.run_once(conn)
    latest = client.get("/transactions").json()[0]
    assert (latest["category"], latest["category_source"]) == ("Groceries", "memory")


def test_approving_a_duplicate_conflicts(client, conn, monkeypatch):
    monkeypatch.setattr(ocr, "read", lambda _: (RECEIPT, 0.98))
    for color in ("white", "black"):
        client.post("/uploads", files=png(color))
        worker.run_once(conn)
    duplicate = client.get("/transactions", params={"status": "duplicate"}).json()[0]
    response = client.patch(f"/transactions/{duplicate['id']}", json={"status": "ok"})
    assert response.status_code == 409


def test_unknown_host_is_refused(client):
    assert client.get("/health", headers={"host": "evil.example"}).status_code == 400


def test_password_protects_every_route(client, monkeypatch):
    monkeypatch.setattr(config, "APP_PASSWORD", "s3cret")
    assert client.get("/transactions").status_code == 401
    assert client.get("/transactions", auth=("me", "wrong")).status_code == 401
    assert client.get("/transactions", auth=("me", "s3cret")).status_code == 200
