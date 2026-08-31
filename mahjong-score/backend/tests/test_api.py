from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(str(tmp_path / "test.db"))
    with TestClient(app) as test_client:
        yield test_client


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_create_and_join_and_score(client: TestClient):
    host = client.post("/api/rooms", json={"nickname": "东家"}).json()
    code = host["room_code"]
    assert host["is_host"] is True
    assert len(code) == 4

    p2 = client.post(f"/api/rooms/{code}/join", json={"nickname": "南家"}).json()
    p3 = client.post(f"/api/rooms/{code}/join", json={"nickname": "西家"}).json()
    p4 = client.post(f"/api/rooms/{code}/join", json={"nickname": "北家"}).json()
    assert p2["is_host"] is False

    full = client.post(f"/api/rooms/{code}/join", json={"nickname": "旁观"})
    assert full.status_code == 409

    dup = client.post(f"/api/rooms/{code}/join", json={"nickname": "南家"})
    assert dup.status_code == 409

    forbidden = client.post(f"/api/rooms/{code}/start", headers=_auth(p2["token"]))
    assert forbidden.status_code == 403

    started = client.post(f"/api/rooms/{code}/start", headers=_auth(host["token"]))
    assert started.status_code == 200
    assert started.json()["status"] == "playing"

    ids = [host["player_id"], p2["player_id"], p3["player_id"], p4["player_id"]]
    bad_sum = client.post(
        f"/api/rooms/{code}/rounds",
        headers=_auth(host["token"]),
        json={"scores": {ids[0]: 8, ids[1]: -2, ids[2]: -2, ids[3]: -3}},
    )
    assert bad_sum.status_code == 400

    ok = client.post(
        f"/api/rooms/{code}/rounds",
        headers=_auth(p2["token"]),
        json={"scores": {ids[0]: 8, ids[1]: -4, ids[2]: -2, ids[3]: -2}},
    )
    assert ok.status_code == 200
    room = ok.json()
    totals = {p["id"]: p["total"] for p in room["players"]}
    assert totals[ids[0]] == 8
    assert totals[ids[1]] == -4
    assert len(room["rounds"]) == 1

    undone = client.delete(f"/api/rooms/{code}/rounds/last", headers=_auth(host["token"]))
    assert undone.status_code == 200
    room = undone.json()
    assert room["rounds"] == []
    assert all(p["total"] == 0 for p in room["players"])

    client.post(
        f"/api/rooms/{code}/rounds",
        headers=_auth(host["token"]),
        json={"scores": {ids[0]: 10, ids[1]: -10, ids[2]: 0, ids[3]: 0}},
    )
    ended = client.post(f"/api/rooms/{code}/end", headers=_auth(host["token"]))
    assert ended.json()["status"] == "ended"

    after = client.post(
        f"/api/rooms/{code}/rounds",
        headers=_auth(host["token"]),
        json={"scores": {ids[0]: 1, ids[1]: -1, ids[2]: 0, ids[3]: 0}},
    )
    assert after.status_code == 409


def test_websocket_snapshot(client: TestClient):
    host = client.post("/api/rooms", json={"nickname": "庄"}).json()
    code = host["room_code"]
    with client.websocket_connect(f"/ws/rooms/{code}?token={host['token']}") as ws:
        message = ws.receive_json()
        assert message["type"] == "snapshot"
        assert message["room"]["code"] == code
        assert message["room"]["players"][0]["online"] is True
