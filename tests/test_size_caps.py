"""Lists and searches refuse a call that asks for too much."""

import pytest
from fastapi.testclient import TestClient

from pephub.main import app

client = TestClient(app)


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/namespaces?page_size=1001",
        "/api/v1/namespaces/geo/projects?limit=1001",
        "/api/v1/namespaces/geo/projects?limit=-1",
        "/api/v1/search/namespaces?limit=1001",
        "/api/v1/schemas?page_size=1001",
        "/api/v1/schemas/geo?page_size=1001",
        "/api/v1/schemas/geo/pep/versions?page_size=1001",
    ],
)
def test_list_cap(path):
    assert client.get(path).status_code == 422


@pytest.mark.parametrize(
    "body", [{"query": "liver", "limit": 101}, {"query": "x" * 1001}]
)
def test_search_cap(body):
    assert client.post("/api/v1/search/", json=body).status_code == 422
