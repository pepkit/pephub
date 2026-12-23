"""An uploaded PEP must not reach the server's settings or files."""

import io

import peprs
import pytest
from fastapi import UploadFile
from fastapi.exceptions import HTTPException

from pephub.environment import clear_environment
from pephub.helpers import load_uploaded_project

TABLE = b"sample_name,protocol\nfrog_1,RNA\n"


def load(files):
    return load_uploaded_project(
        [UploadFile(io.BytesIO(content), filename=name) for name, content in files]
    )


def test_pep_cannot_read_server_settings(monkeypatch):
    monkeypatch.setenv("FAKE_SECRET", "leaked")
    clear_environment()
    project = peprs.Project.from_dict(
        {
            "config": {
                "pep_version": "2.1.0",
                "sample_modifiers": {
                    "append": {"path": "source"},
                    "derive": {
                        "attributes": ["path"],
                        "sources": {"source": "$FAKE_SECRET"},
                    },
                },
            },
            "samples": [{"sample_name": "frog_1"}],
        }
    )
    assert "leaked" not in str([s.to_dict() for s in project.samples])


def test_normal_uploads_still_work():
    assert len(load([("t.csv", TABLE)]).samples) == 1
    config = b"""
pep_version: 2.1.0
sample_table: ./t.csv
subsample_table: null
imports: [other.yaml]
project_modifiers:
  amend:
    second:
      sample_table: t2.csv
"""
    files = [
        ("c.yaml", config),
        ("t.csv", TABLE),
        ("t2.csv", TABLE),
        ("other.yaml", b"pep_version: 2.1.0\nsample_table: t.csv\n"),
    ]
    assert len(load(files).samples) == 1


@pytest.mark.parametrize(
    "config",
    [
        "sample_table: {outside}",
        "sample_table: ../{name}/t.csv",
        "sample_table: t.csv\nsubsample_table: [{outside}]",
        "sample_table: t.csv\nimports: {outside}",
        "sample_table: t.csv\nproject_modifiers: {{import: [{outside}]}}",
        "sample_table: t.csv\nproject_modifiers: {{amend: {{a: {{sample_table: {outside}}}}}}}",
        "sample_table: {outside}\nsample_table: t.csv",
        "x: &x {{sample_table: {outside}}}\n<<: *x",
        "sample_table: t.csv\nimports: nested.txt",
    ],
)
def test_config_cannot_name_files_outside_the_upload(config, tmp_path):
    outside = tmp_path / "t.csv"
    outside.write_bytes(TABLE)
    text = "pep_version: 2.1.0\n" + config.format(outside=outside, name=tmp_path.name)
    files = [
        ("c.yaml", text.encode()),
        ("t.csv", TABLE),
        ("nested.txt", f"sample_table: {outside}".encode()),
    ]
    with pytest.raises(HTTPException) as error:
        load(files)
    assert error.value.status_code == 400


@pytest.mark.parametrize("name", ["../t.csv", "/tmp/t.csv", "a\\t.csv", "$HOME.csv"])
def test_filename_cannot_leave_the_upload_folder(name):
    with pytest.raises(HTTPException) as error:
        load([("ok.csv", TABLE), (name, TABLE)])
    assert error.value.status_code == 400
