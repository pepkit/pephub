import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pephub.const import JWT_SECRET
from pephub.refresh_tokens import RefreshTokenStore
from pephub.routers.auth import base
from pephub.routers.auth.base import DEVICE_CODES, auth

CLAIMS = {"login": "alice", "orgs": ["lab"], "id": 1}


@pytest.fixture
def client(monkeypatch):
    store = RefreshTokenStore()
    monkeypatch.setattr(base, "refresh_store", store)
    app = FastAPI()
    app.include_router(auth)
    c = TestClient(app)
    c.store = store
    return c


def _device_login(client):
    DEVICE_CODES["dc"] = {
        "token": "jwt-from-github-login",
        "claims": CLAIMS,
        "client_host": "testclient",
    }
    return client.post("/auth/device/token", headers={"device-code": "dc"})


def test_issue(client):
    r = _device_login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["jwt_token"] == "jwt-from-github-login"
    assert body["refresh_token"]


def test_refresh_returns_valid_jwt_and_new_refresh(client):
    old = _device_login(client).json()["refresh_token"]
    r = client.post("/auth/token/refresh", json={"refresh_token": old})
    assert r.status_code == 200
    body = r.json()
    assert body["refresh_token"] != old
    decoded = jwt.decode(body["jwt_token"], JWT_SECRET, algorithms=["HS256"])
    assert decoded["login"] == "alice"
    # new JWT works on an authenticated endpoint
    s = client.get("/auth/session", headers={"Authorization": body["jwt_token"]})
    assert s.status_code == 200


def test_rotation_chain(client):
    t = _device_login(client).json()["refresh_token"]
    for _ in range(3):
        r = client.post("/auth/token/refresh", json={"refresh_token": t})
        assert r.status_code == 200
        t = r.json()["refresh_token"]


def test_two_jobs_can_refresh_at_once(client):
    shared = _device_login(client).json()["refresh_token"]
    for _ in range(2):
        r = client.post("/auth/token/refresh", json={"refresh_token": shared})
        assert r.status_code == 200
        # each job's new token works
        t = r.json()["refresh_token"]
        r = client.post("/auth/token/refresh", json={"refresh_token": t})
        assert r.status_code == 200


def test_late_reuse_refused_and_revokes_family(client):
    client.store._grace = -1
    old = _device_login(client).json()["refresh_token"]
    new = client.post("/auth/token/refresh", json={"refresh_token": old}).json()[
        "refresh_token"
    ]
    assert (
        client.post("/auth/token/refresh", json={"refresh_token": old}).status_code
        == 401
    )
    # the reuse also killed the newer token
    assert (
        client.post("/auth/token/refresh", json={"refresh_token": new}).status_code
        == 401
    )


def test_unknown_token(client):
    r = client.post("/auth/token/refresh", json={"refresh_token": "nope"})
    assert r.status_code == 401


def test_revoke_token(client):
    t = _device_login(client).json()["refresh_token"]
    assert (
        client.post("/auth/token/revoke", json={"refresh_token": t}).status_code == 202
    )
    assert (
        client.post("/auth/token/refresh", json={"refresh_token": t}).status_code == 401
    )


def test_revoke_all_for_login(client):
    t = _device_login(client).json()["refresh_token"]
    jwt_token = client.post("/auth/token/refresh", json={"refresh_token": t}).json()
    r = client.delete(
        "/auth/token/refresh", headers={"Authorization": jwt_token["jwt_token"]}
    )
    assert r.status_code == 202 and r.json()["revoked"] >= 1
    assert (
        client.post(
            "/auth/token/refresh", json={"refresh_token": jwt_token["refresh_token"]}
        ).status_code
        == 401
    )


def test_expiry(client):
    store = RefreshTokenStore(ttl=-1)
    base.refresh_store = store
    t = store.issue(CLAIMS)
    assert (
        client.post("/auth/token/refresh", json={"refresh_token": t}).status_code == 401
    )


def test_rotation_does_not_extend_the_chain(client):
    t = client.store.issue(CLAIMS)
    first = client.store._records[next(iter(client.store._records))]["expires"]
    _, new = client.store.rotate(t)
    assert all(r["expires"] == first for r in client.store._records.values())
