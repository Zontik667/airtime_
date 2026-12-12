"""API tests: accounts, ownership, live WebSocket, upload validation."""
import uuid

import pytest
from fastapi.testclient import TestClient

import main
from test_detection import pose


def client():
    c = TestClient(main.app)
    name = uuid.uuid4().hex[:10]
    r = c.post("/api/auth/register", json={"username": name,
               "email": f"{name}@example.com", "password": "password123"})
    assert r.status_code == 200, r.text
    return c


def live_jump(c, T=0.5):
    result = None
    with c.websocket_connect("/ws/live") as ws:
        for i in range(150):
            t = i / 60
            up = 9.81 / 2 * (t - 1) * (T - (t - 1)) * 500 if 1 < t < 1 + T else 0
            p = pose(up, up, up) / [1000, 1000, 1]
            ws.send_json({"t": t, "w": 1000, "h": 1000, "lm": p.tolist()})
            for e in ws.receive_json()["events"]:
                if e["type"] == "result":
                    result = e
    return result


def test_live_save_progress_delete():
    c = client()
    assert c.get("/api/progress").json()["total"] == 0
    r = live_jump(c)
    assert abs(r["jump"]["air_time_ms"] - 500) < 35
    saved = c.post("/api/results", json={"source": "live", "result_id": r["result_id"],
                                         "air_time_ms": 9999}).json()
    assert saved["air_time_ms"] == r["jump"]["air_time_ms"]     # client value ignored
    again = c.post("/api/results", json={"source": "live", "result_id": r["result_id"]})
    assert again.json()["id"] == saved["id"]                    # no duplicates
    stats = c.get("/api/progress").json()
    assert stats["total"] == 1 and stats["best_air_time_ms"] == saved["air_time_ms"]
    other = client()
    assert other.delete(f"/api/results/{saved['id']}").status_code == 404
    assert c.delete(f"/api/results/{saved['id']}").status_code == 200
    assert c.get("/api/results").json() == []


def test_auth_required_and_account_deletion():
    anon = TestClient(main.app)
    for url in ("/api/results", "/api/progress", "/api/coach", "/api/trainings"):
        assert anon.get(url).status_code == 401
    c = client()
    c.post("/api/trainings", json={"training_date": "2026-01-02", "description": "x"})
    assert len(c.get("/api/trainings").json()) == 1
    assert c.request("DELETE", "/api/account", json={"password": "nope"}).status_code == 403
    assert c.request("DELETE", "/api/account",
                     json={"password": "password123"}).status_code == 200
    assert c.get("/api/results").status_code == 401


def test_upload_validation():
    c = TestClient(main.app)
    r = c.post("/api/videos", files={"file": ("a.txt", b"hi")})
    assert r.status_code == 415
    r = c.post("/api/videos", files={"file": ("a.mp4", b"not a video")})
    assert r.status_code == 422 and "Cannot read" in r.json()["detail"]


def test_cross_origin_rejected():
    c = TestClient(main.app)
    r = c.post("/api/auth/logout", headers={"origin": "http://evil.example"})
    assert r.status_code == 403
    with pytest.raises(Exception):
        with c.websocket_connect("/ws/live", headers={"origin": "http://evil.example"}):
            pass


def test_coach_uses_only_stored_data():
    c = client()
    r = c.post("/api/coach/chat", json={"message": "How am I doing?"}).json()
    assert r["is_ai"] is False and "no saved jumps" in r["reply"]
