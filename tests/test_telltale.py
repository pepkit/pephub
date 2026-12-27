"""Telltale (pephub/telltale_app.py): that its settings outlive
``clear_environment()``, who may read what it records, and who may send a note.

tests/conftest.py points it at a throwaway SQLite file. No database server is
needed: none of these tests touches PEPhub's own tables.
"""

import os

import jwt
import sqlalchemy as sa
from fastapi.testclient import TestClient

from pephub.const import JWT_SECRET
from pephub.helpers import jwt_encode_user_data
from pephub.main import app  # imports clear_environment() and runs it
from pephub.telltale_app import tt

TT = "/api/v1/_telltale"
FEEDBACK = "/api/v1/feedback"

ADMIN = {
    "Authorization": "Bearer "
    + jwt_encode_user_data(
        {"login": "TT-Admin", "id": 9, "name": "Ada Admin", "email": "ada@example.org"}
    )
}
USER = {
    "Authorization": "Bearer " + jwt_encode_user_data({"login": "someone", "id": 2})
}
FORGED = {
    "Authorization": "Bearer "
    + jwt.encode({"login": "tt-admin"}, "not-the-secret", algorithm="HS256")
}


def stored(table: str) -> list:
    """Every row telltale has written to one of its tables, after a flush."""
    tt.buffer.flush()
    engine = sa.create_engine(tt.cfg.db_url)
    with engine.connect() as conn:
        rows = conn.execute(sa.text(f"select * from telltale_{table}")).mappings()
        return [dict(row) for row in rows]


def test_settings_outlive_clear_environment():
    """pephub/main.py wipes the environment at start-up so an uploaded PEP
    cannot read a secret. Telltale must have read its settings before that."""
    # The environment really is gone: nothing below could read a setting now.
    assert "TELLTALE_DB_URL" not in os.environ
    assert "TELLTALE_ADMINS" not in os.environ

    assert tt.cfg.enabled
    assert tt.cfg.db_url.startswith("sqlite:///")
    assert tt.cfg.app == "pephub"
    assert tt.cfg.api_prefix == "/api/v1"
    assert tt.cfg.private_data is True
    # Not asked for in the form, and dropped if a signed-out sender sends one.
    assert tt.cfg.anon_contact is False
    # Signed-in callers only.
    assert tt.cfg.open_intake is False

    # Live: the routes are mounted and the store works.
    client = TestClient(app)
    assert (
        client.post(FEEDBACK, json={"text": "alive"}, headers=USER).status_code == 201
    )


def test_only_listed_admins_can_read():
    client = TestClient(app)
    # Telltale answers an API call without credentials as for a path that is
    # not there, so nothing says PEPhub runs it.
    for headers in ({}, USER, FORGED):
        assert client.get(f"{TT}/whoami", headers=headers).status_code == 404
        assert client.get(f"{TT}/feedback", headers=headers).status_code == 404

    res = client.get(f"{TT}/whoami", headers=ADMIN)
    assert res.status_code == 200
    assert res.json()["access"] == "admin"
    assert client.get(f"{TT}/feedback", headers=ADMIN).status_code == 200


def test_a_note_needs_a_signed_in_sender():
    client = TestClient(app)
    # Signed out: the route answers as for a path the app does not have, and
    # nothing is stored. A token PEPhub did not issue is refused before that.
    assert client.post(FEEDBACK, json={"text": "not stored"}).status_code in (404, 405)
    assert (
        client.post(FEEDBACK, json={"text": "not stored"}, headers=FORGED).status_code
        == 401
    )

    res = client.post(FEEDBACK, json={"text": "signed in"}, headers=USER)
    assert res.status_code == 201, res.text

    notes = {note["text_scrubbed"]: note for note in stored("feedback")}
    assert "not stored" not in notes
    assert notes["signed in"]["contact"] == "someone"


def test_the_sign_in_wins_over_a_typed_contact():
    client = TestClient(app)
    res = client.post(
        FEEDBACK,
        json={"text": "typed a contact", "contact": "someone@else.org"},
        headers=ADMIN,
    )
    assert res.status_code == 201, res.text

    note = {n["text_scrubbed"]: n for n in stored("feedback")}["typed a contact"]
    assert note["contact"] == "tt-admin (Ada Admin <ada@example.org>)"


def test_a_project_name_is_never_recorded():
    """A 404 names the project a caller asked for, and a private project's name
    is private. The scrub patterns in telltale_app.py keep it out."""
    client = TestClient(app)
    name = "telltale-hidden-frogs"
    client.get(f"/api/v1/projects/someone/{name}")
    client.get(f"/api/v1/projects/someone/{name}?tag=v9")

    everything = repr(stored("event")) + repr(stored("grp")) + repr(stored("rollup"))
    assert name not in everything


def test_the_telltale_api_is_outside_the_limits():
    """A telltale key is not a PEPhub token, so access.admit must not try to
    resolve it; it would answer 401 before telltale saw the call."""
    from pephub.access.admit import TELLTALE_PREFIX

    assert TELLTALE_PREFIX == TT
    client = TestClient(app)
    key = {"Authorization": "Bearer a-telltale-key-aaaaaaaa"}
    res = client.get(f"{TT}/whoami", headers=key)
    # Telltale's own answer (no such key), not PEPhub's "invalid_token".
    assert res.status_code == 404
    assert "invalid_token" not in res.text
    # On any other route PEPhub refuses the same header.
    other = client.post(FEEDBACK, json={"text": "no"}, headers=key)
    assert other.status_code == 401
    assert "invalid_token" in other.text


def test_a_forged_token_is_nobody():
    """telltale_app decodes the token itself, so it must use PEPhub's secret."""
    from pephub.telltale_app import actor, authorize

    class _Request:
        def __init__(self, headers):
            self.headers = headers

    good = jwt.encode({"login": "tt-admin"}, JWT_SECRET, algorithm="HS256")
    assert actor(_Request({"authorization": f"Bearer {good}"})) == "tt-admin"
    assert authorize(_Request({"authorization": f"Bearer {good}"})) == "admin"
    assert actor(_Request(FORGED)) is None
    assert authorize(_Request(FORGED)) is None
    assert actor(_Request({})) is None
