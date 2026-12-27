"""
Upload a small PEP, read it back through the API, then delete it.
Needs a running database, but no data loaded in advance.
"""

import io
import os
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from pephub.helpers import jwt_encode_user_data
from pephub.main import app

from .conftest import needs_database

pytestmark = needs_database

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
NAMESPACE = "pephub-test"
NAME = "frogs"
SCHEMA = "pep"
SCHEMA_URL = f"/api/v1/schemas/{NAMESPACE}"
OWNER = {
    "Authorization": f"Bearer {jwt_encode_user_data({'login': NAMESPACE, 'id': 1, 'orgs': []})}"
}
OTHER = {
    "Authorization": f"Bearer {jwt_encode_user_data({'login': 'someone-else', 'id': 2, 'orgs': []})}"
}


def upload(client, url, is_private=False):
    """Upload the frogs PEP to url, with the schema every project must point at."""
    # clear anything left over from an earlier failed run
    cleanup(client, url)
    res = client.post(
        f"{SCHEMA_URL}/files",
        data={"schema_name": SCHEMA, "version": "1.0.0"},
        files={"schema_file": ("pep.yaml", b"type: object\n")},
        headers=OWNER,
    )
    assert res.status_code == 202, res.text

    files = [
        ("files", (f, Path(DATA, f).read_bytes()))
        for f in ["project_config.yaml", "sample_table.csv"]
    ]
    res = client.post(
        f"/api/v1/namespaces/{NAMESPACE}/projects/files",
        data={
            "name": url.rsplit("/", 1)[1],
            "pep_schema": f"{NAMESPACE}/{SCHEMA}:1.0.0",
            "is_private": str(is_private).lower(),
        },
        files=files,
        headers=OWNER,
    )
    assert res.status_code == 202, res.text


def cleanup(client, url):
    client.delete(url, headers=OWNER)
    client.delete(f"{SCHEMA_URL}/{SCHEMA}", headers=OWNER)


def test_upload_read_delete_project():
    client = TestClient(app)
    url = f"/api/v1/projects/{NAMESPACE}/{NAME}"
    upload(client, url)
    try:
        assert client.get(url).status_code == 200
        assert client.get(f"{url}/config").status_code == 200
        samples = client.get(f"{url}/samples").json()
        assert [s["sample_name"] for s in samples["items"]] == ["frog_1", "frog_2"]
        assert client.get(f"{url}/samples/frog_1").status_code == 200
        assert client.get(f"{url}/samples/no-such-frog").status_code == 404
        assert client.get(f"{url}-missing").status_code == 404

        # only the owner may delete
        assert client.delete(url).status_code == 401
        assert client.delete(url, headers=OTHER).status_code == 403
        assert client.get(url).status_code == 200

        assert client.delete(url, headers=OWNER).status_code == 202
        assert client.get(url).status_code == 404
    finally:
        cleanup(client, url)


def test_namespace_counts_hide_private_projects():
    client = TestClient(app)
    url = f"/api/v1/projects/{NAMESPACE}/{NAME}-private"
    upload(client, url, is_private=True)
    try:

        def counts(headers=None):
            info = client.get(f"/api/v1/namespaces/{NAMESPACE}/", headers=headers)
            return info.json()["number_of_projects"], info.json()["number_of_samples"]

        assert counts(OWNER) == (1, 2)
        assert counts() == (0, 0)
        assert counts(OTHER) == (0, 0)
    finally:
        cleanup(client, url)


def test_private_project_is_hidden_from_stars_and_validation():
    client = TestClient(app)
    url = f"/api/v1/projects/{NAMESPACE}/{NAME}-private"
    upload(client, url, is_private=True)
    project = {"namespace": NAMESPACE, "name": f"{NAME}-private", "tag": "default"}
    stars = "/api/v1/namespaces/{}/stars"
    try:
        res = client.post(stars.format("someone-else"), json=project, headers=OTHER)
        assert res.status_code == 404
        form = {
            "pep_registry": f"{NAMESPACE}/{NAME}-private:default",
            "schema": "type: object",
        }
        res = client.post("/api/v1/eido/validate", data=form, headers=OTHER)
        assert res.status_code == 404
        res = client.post("/api/v1/eido/validate", data=form, headers=OWNER)
        assert res.json()["valid"] is True
        res = client.post(stars.format(NAMESPACE), json=project, headers=OWNER)
        assert res.status_code == 202
        assert client.get(stars.format(NAMESPACE), headers=OWNER).json()["count"] == 1
    finally:
        cleanup(client, url)


def test_star_is_hidden_once_the_project_is_private():
    client = TestClient(app)
    url = f"/api/v1/projects/{NAMESPACE}/{NAME}"
    upload(client, url)
    project = {"namespace": NAMESPACE, "name": NAME, "tag": "default"}
    stars = "/api/v1/namespaces/someone-else/stars"
    try:
        assert client.post(stars, json=project, headers=OTHER).status_code == 202
        assert client.get(stars, headers=OTHER).json()["count"] == 1
        res = client.patch(url, json={"is_private": True}, headers=OWNER)
        assert res.status_code == 202, res.text
        favorites = client.get(stars, headers=OTHER).json()
        assert (favorites["count"], favorites["results"]) == (0, [])
    finally:
        cleanup(client, url)


def test_numeric_sample_names_stay_text():
    """Names like 007 must survive upload, save and download unchanged."""
    client = TestClient(app)
    url = f"/api/v1/projects/{NAMESPACE}/{NAME}"
    upload(client, url)
    try:
        client.delete(url, headers=OWNER)
        res = client.post(
            f"/api/v1/namespaces/{NAMESPACE}/projects/files",
            data={"name": NAME, "pep_schema": f"{NAMESPACE}/{SCHEMA}:1.0.0"},
            files=[("files", ("t.csv", b"sample_name,score\n007,1\n8,2\n"))],
            headers=OWNER,
        )
        assert res.status_code == 202, res.text

        def names():
            items = client.get(f"{url}/samples").json()["items"]
            return [s["sample_name"] for s in items]

        assert names() == ["007", "8"]
        csv = client.get(f"{url}/convert", params={"filter": "csv"}).text
        assert csv == "sample_name,score\n007,1\n8,2\n"

        # saving the table back, as the website does
        project = client.get(url, params={"with_id": True}).json()
        config = client.get(f"{url}/config").json()["config"]
        body = {"sample_table": project["samples"], "project_config_yaml": config}
        with mock.patch("pephub.routers.api.v1.helpers.get_db") as get_db:
            get_db().schema.get.return_value = {
                "properties": {
                    "samples": {
                        "items": {"properties": {"sample_name": {"type": "string"}}}
                    }
                }
            }
            res = client.patch(url, json=body, headers=OWNER)
        assert res.status_code == 202, res.text
        assert names() == ["007", "8"]

        res = client.post(f"{url}/views/one", json=["007"], headers=OWNER)
        assert res.status_code == 202, res.text
        for path in (f"{url}/zip", f"{url}/views/one/zip"):
            with zipfile.ZipFile(io.BytesIO(client.get(path).content)) as z:
                table = z.read("sample_table.csv").decode()
            assert table.startswith("sample_name,score\n007,1\n")
    finally:
        cleanup(client, url)
