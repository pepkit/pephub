import os
import sys

myPath = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, myPath + "/../")

from fastapi.testclient import TestClient

from pephub.main import app

client = TestClient(app)


# fetch base route
def test_base():
    res = client.get("/")
    assert res.status_code == 200


def test_health_routes_need_no_caller():
    for path in ("/health/live", "/health/ready"):
        res = client.get(path)
        assert res.status_code == 200, path
        assert res.json()["status"] == "UP"
