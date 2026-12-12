import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_and_pages(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/").status_code == 200
    assert client.get("/preview").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_validation_errors(client):
    r = client.post("/generate-dxf", json={"dimensions": {"length": 15000}})
    assert r.status_code == 422
    assert client.post("/upload-plan", files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 415
    assert client.get("/download-dxf", params={"project_id": 9999}).status_code == 404


def test_websocket_progress(client):
    with client.websocket_connect("/progress?client_id=t") as ws:
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"


def test_upload_detects_a_synthetic_plan(client):
    img = Image.new("RGB", (900, 600), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, 840, 540], outline="black", width=8)
    d.line([450, 60, 450, 540], fill="black", width=6)
    d.line([60, 300, 450, 300], fill="black", width=6)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = client.post("/upload-plan", files={"file": ("plan.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200
    assert r.json()["detection"]["walls"] >= 6


def test_generate_all_and_downloads(client):
    r = client.post("/generate-all", json={"client_id": "t2", "dimensions": {}})
    assert r.status_code == 200, r.text
    body = r.json()
    pid = body["project_id"]
    names = {f["filename"] for f in body["files"]}
    assert {"building.dxf", "building.obj", "building.stl", "building.glb", "download_project.zip",
            "typical_floor_plan.png", "front_elevation.png", "section_AA.png", "dxf_preview.png"} <= names
    for url, ctype in (("/download-dxf", None), ("/download-obj", None), ("/download-stl", None)):
        assert client.get(url, params={"project_id": pid}).status_code == 200
    z = client.get("/download-zip", params={"project_id": pid})
    assert z.status_code == 200
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        n = zf.namelist()
        assert "dxf/building.dxf" in n and "3d/building.obj" in n and "metadata.json" in n
    assert len(client.get("/api/downloads").json()) >= 4
    assert client.get("/preview", params={"project_id": pid, "format": "json"}).json()["id"] == pid


def test_auth_flow(client):
    assert client.post("/auth/register", json={"username": "alice", "password": "secret12"}).status_code == 200
    assert client.post("/auth/register", json={"username": "alice", "password": "secret12"}).status_code == 409
    ok = client.post("/auth/login", data={"username": "alice", "password": "secret12"})
    assert ok.status_code == 200 and ok.json()["access_token"]
    assert client.post("/auth/login", data={"username": "alice", "password": "wrong"}).status_code == 401
