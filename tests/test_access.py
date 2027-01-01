"""Who is calling and how much they may call: pephub/access."""

import logging
import time

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from pephub.access import admit as admit_module
from pephub.access.admit import admit
from pephub.access.caller import resolve_caller
from pephub.access.ratelimit import client_ip, ip_key
from pephub.access.settings import get_settings
from pephub.dependencies import get_namespace_access_list
from pephub.helpers import jwt_encode_user_data


@pytest.fixture
def settings(monkeypatch):
    """Small limits, enforcing."""

    def set_env(**env):
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()

    set_env(
        PEPHUB_LIMITS_MODE="enforce",
        PEPHUB_ANON_PER_MINUTE="3",
        PEPHUB_USER_PER_MINUTE="5",
        PEPHUB_ANON_SEARCH_PER_MINUTE="2",
    )
    monkeypatch.delenv("PEPHUB_CLIENT_IP_HEADER", raising=False)
    admit_module.MINUTE_LIMITER.reset()
    admit_module.DAY_LIMITER.reset()
    yield set_env
    get_settings.cache_clear()


@pytest.fixture
def client(settings):
    app = FastAPI(dependencies=[Depends(admit)])

    @app.get("/api/v1/_version")
    def version():
        return {"v": 1}

    @app.get("/health/ready")
    def ready():
        return {"status": "UP", "checks": []}

    @app.get("/api/v1/projects/geo/gse1")
    def project():
        return {"name": "gse1"}

    @app.get("/api/v1/access")
    def access(access: list = Depends(get_namespace_access_list)):
        return access

    @app.post("/api/v1/search/")
    def search():
        return {}

    @app.post("/auth/user/keys")
    def mint():
        return {}

    return TestClient(app)


def _request(headers):
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": ("203.0.113.9", 1234),
    }
    return Request(scope)


def _status(fn):
    try:
        fn()
    except Exception as e:
        return getattr(e, "status_code", None), getattr(e, "detail", None)
    return 200, None


BAD_TOKENS = [
    "Bearer xyz_key_from_elsewhere",
    "Bearer NOTAUTHORIZED",
    "Bearer null",
    "garbage",
    f"Bearer {jwt_encode_user_data({'login': 'alice'}, exp=int(time.time()) - 10)}",
]


# -- who is calling ---------------------------------------------------------------


@pytest.mark.parametrize("value", BAD_TOKENS)
def test_bad_token_is_401_when_enforcing(settings, value):
    status, detail = _status(lambda: resolve_caller(_request({"Authorization": value})))
    assert status == 401
    assert detail["error"] == "invalid_token"


@pytest.mark.parametrize("mode", ["report", "off"])
def test_bad_token_is_anonymous_until_enforcing(settings, mode, caplog):
    settings(PEPHUB_LIMITS_MODE=mode)
    with caplog.at_level(logging.WARNING):
        caller = resolve_caller(_request({"Authorization": BAD_TOKENS[-1]}))
    assert caller.kind == "anonymous"
    assert caller.session is None
    assert ("kind=invalid_token" in caplog.text) == (mode == "report")


def test_pephub_token_with_or_without_bearer(settings):
    token = jwt_encode_user_data({"login": "alice"})
    for value in (f"Bearer {token}", token):
        caller = resolve_caller(_request({"Authorization": value}))
        assert caller.kind == "user"
        assert caller.session["login"] == "alice"


def test_private_namespaces_need_a_pephub_token(client):
    assert client.get("/api/v1/access").json() == []
    token = jwt_encode_user_data({"login": "alice", "orgs": ["lab"]})
    r = client.get("/api/v1/access", headers={"Authorization": f"Bearer {token}"})
    assert r.json() == ["alice", "lab"]


# -- the client address -----------------------------------------------------------


def test_ip_key_groups_ipv6_by_64():
    assert ip_key("2001:db8:1:2:3:4:5:6") == ip_key("2001:db8:1:2:ffff::1")
    assert ip_key("2001:db8:1:2::1") != ip_key("2001:db8:1:3::1")
    assert ip_key("203.0.113.9") == "203.0.113.9"


def test_client_ip(settings):
    req = _request({"X-Real-IP": "198.51.100.7", "X-Forwarded-For": "198.51.100.1"})
    assert client_ip(req) == "203.0.113.9"  # header not trusted unless named
    settings(PEPHUB_CLIENT_IP_HEADER="X-Real-IP")
    assert client_ip(req) == "198.51.100.7"
    assert client_ip(_request({})) == "203.0.113.9"
    assert client_ip(_request({"X-Real-IP": "<script>"})) == "203.0.113.9"


# -- admission --------------------------------------------------------------------


def test_anonymous_refused_at_the_limit_when_enforcing(client):
    for _ in range(3):
        assert client.get("/api/v1/projects/geo/gse1").status_code == 200
    r = client.get("/api/v1/projects/geo/gse1")
    assert r.status_code == 429
    assert r.json()["detail"]["error"] == "rate_limited"
    assert "Sign in to PEPhub" in r.json()["detail"]["message"]
    assert int(r.headers["Retry-After"]) >= 1


def test_search_has_a_lower_limit_of_its_own(client):
    for _ in range(2):
        assert client.post("/api/v1/search/").status_code == 200
    assert client.post("/api/v1/search/").status_code == 429
    # other calls still have room
    assert client.get("/api/v1/projects/geo/gse1").status_code == 200


def test_report_mode_never_refuses(client, settings):
    settings(PEPHUB_LIMITS_MODE="report")
    for _ in range(10):
        assert client.get("/api/v1/projects/geo/gse1").status_code == 200
        assert client.post("/api/v1/search/").status_code == 200


def test_signed_in_has_its_own_bucket(client):
    for _ in range(3):
        client.get("/api/v1/projects/geo/gse1")
    headers = {"Authorization": f"Bearer {jwt_encode_user_data({'login': 'alice'})}"}
    for _ in range(5):
        r = client.get("/api/v1/projects/geo/gse1", headers=headers)
        assert r.status_code == 200
    assert client.get("/api/v1/projects/geo/gse1", headers=headers).status_code == 429


def test_sign_in_route_limit_applies_in_report_mode(client, settings):
    settings(PEPHUB_LIMITS_MODE="report")
    for _ in range(5):
        assert client.post("/auth/user/keys").status_code == 200
    assert client.post("/auth/user/keys").status_code == 429


def test_exempt_routes_are_never_limited(client):
    for _ in range(10):
        assert client.get("/api/v1/_version").status_code == 200
        assert client.get("/health/ready").status_code == 200
