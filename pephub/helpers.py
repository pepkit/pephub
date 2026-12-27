import io
import json
import os
import shutil
import tempfile
import zipfile
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Union

import jwt
import pandas as pd
import peprs
import yaml
from fastapi import Response, UploadFile
from fastapi.exceptions import HTTPException
from peprs.const import (
    CONFIG_KEY,
    SAMPLE_RAW_DICT_KEY,
    SUBSAMPLE_RAW_DICT_KEY,
)

from .const import JWT_EXPIRATION, JWT_SECRET

# peprs.const does not export these — they are PEP config schema strings.
CFG_SAMPLE_TABLE_KEY = "sample_table"
CFG_SUBSAMPLE_TABLE_KEY = "subsample_table"
NAME_KEY = "name"

MAX_UNFOLDED_YAML = 1_000_000  # characters and values, on top of the file's own size


def jwt_encode_user_data(user_data: dict, exp: datetime = None) -> str:
    """
    Encode user data into a JWT token.

    :param user_data: user data to encode
    :param exp: expiration time for the token
    """
    exp = exp or datetime.utcnow() + timedelta(minutes=JWT_EXPIRATION)
    encoded_user_data = jwt.encode(
        {**user_data, "exp": exp}, JWT_SECRET, algorithm="HS256"
    )
    if isinstance(encoded_user_data, bytes):
        encoded_user_data = encoded_user_data.decode("utf-8")
    return encoded_user_data


def load_user_yaml(text: Union[str, bytes]) -> Any:
    """
    Parse YAML from a user. Aliases let a tiny file stand for billions of values,
    so refuse one that would unfold to far more than the file itself holds.

    :param text: YAML text
    :return: the parsed value
    """
    data = yaml.safe_load(text)
    limit = MAX_UNFOLDED_YAML + len(text)
    sizes = {}

    def size(value: Any) -> int:
        if not isinstance(value, (dict, list)):
            return 1 + len(value) if isinstance(value, str) else 1
        if id(value) not in sizes:
            sizes[id(value)] = limit + 1  # stays this way if it contains itself
            items = [*value, *value.values()] if isinstance(value, dict) else value
            sizes[id(value)] = 1 + sum(size(item) for item in items)
        return sizes[id(value)]

    if size(data) > limit:
        raise yaml.YAMLError("it repeats too much content through aliases")
    return data


def zip_pep(project: Dict[str, Any]) -> Response:
    """
    Zip a project up to download

    :param project: raw project dict to zip
    """

    content_to_zip = {}
    config = project[CONFIG_KEY]
    project_name = config[NAME_KEY]

    if project[SAMPLE_RAW_DICT_KEY] is not None:
        config[CFG_SAMPLE_TABLE_KEY] = "sample_table.csv"
        content_to_zip["sample_table.csv"] = pd.DataFrame(
            project[SAMPLE_RAW_DICT_KEY]
        ).to_csv(index=False)

    # A view comes without subsamples, and its config must not name their tables
    project.setdefault(SUBSAMPLE_RAW_DICT_KEY, [])
    if project[SUBSAMPLE_RAW_DICT_KEY] is not None:
        if not isinstance(project[SUBSAMPLE_RAW_DICT_KEY], list):
            config[CFG_SUBSAMPLE_TABLE_KEY] = ["subsample_table1.csv"]
            content_to_zip["subsample_table1.csv"] = pd.DataFrame(
                project[SUBSAMPLE_RAW_DICT_KEY]
            ).to_csv(index=False)
        else:
            config[CFG_SUBSAMPLE_TABLE_KEY] = []
            for number, file in enumerate(project[SUBSAMPLE_RAW_DICT_KEY]):
                file_name = f"subsample_table{number + 1}.csv"
                config[CFG_SUBSAMPLE_TABLE_KEY].append(file_name)
                content_to_zip[file_name] = pd.DataFrame(file).to_csv(index=False)

    content_to_zip[f"{project_name}_config.yaml"] = yaml.dump(config, indent=4)

    zip_filename = project_name or f"downloaded_pep_{date.today()}"
    return zip_conv_result(content_to_zip, filename=zip_filename)


def zip_conv_result(conv_result: dict, filename: str = "project.zip") -> Response:
    """
    Given a dictionary of converted results, zip them up and return a response

    :param conv_result: dictionary of converted results
    :param filename: name of the zip
    return Response: response object
    """
    mf = io.BytesIO()

    with zipfile.ZipFile(mf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, res in conv_result.items():
            # Add file, at correct path
            zf.writestr(name, str.encode(res))

    # Grab ZIP file from in-memory, make response with correct MIME-type
    resp = Response(
        mf.getvalue(),
        media_type="application/x-zip-compressed",
        headers={"Content-Disposition": f"attachment;filename={filename}"},
    )

    return resp


def download_yaml(content: dict, file_name: str = "unnamed.yaml") -> Response:
    """
    Convert json/dict to downloading io format

    :param content: content of the file
    :param file_name: name of the file
    return Response: response object
    """

    yaml_string = yaml.dump(content)

    yaml_bytes = io.BytesIO()
    yaml_bytes.write(yaml_string.encode("utf-8"))
    yaml_bytes.seek(0)  # Move the pointer to the start of the stream

    # Create a streaming response with the YAML data
    return Response(
        yaml_bytes.getvalue(),
        media_type="application/x-yaml",
        headers={"Content-Disposition": f"attachment; filename={file_name}"},
    )


def download_json(content: dict, file_name: str = "unnamed.json") -> Response:
    """
    Convert json/dict to downloading io format

    :param content: content of the file
    :param file_name: name of the file
    return Response: response object
    """

    json_string = json.dumps(content)

    json_bytes = io.BytesIO()
    json_bytes.write(json_string.encode("utf-8"))
    json_bytes.seek(0)

    return Response(
        json_bytes.getvalue(),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={file_name}"},
    )


def build_authorization_url(
    client_id: str,
    redirect_uri: str,
    state: str,
) -> str:
    """
    Helper function to build an authorization url
    for logging in with GitHub
    """
    auth_url = f"https://github.com/login/oauth/authorize?client_id={client_id}&redirect_uri={redirect_uri}&state={state}&scope=read:org"
    return auth_url


def find_yaml_file_in_file_list(files: List[UploadFile]) -> Union[UploadFile, None]:
    """
    Given a list of files uploaded by a user, find the
    file that ends with `.yaml` and return it. If no file
    is found, return None
    """
    for file in files:
        if file.filename.endswith(".yaml"):
            return file
    return None


def find_csv_file_in_file_list(files: List[UploadFile]) -> Union[UploadFile, None]:
    """
    Given a list of files uploaded by a user, find the
    file that ends with `.csv` and return it. If no file
    is found, return None
    """
    for file in files:
        if file.filename.endswith(".csv"):
            return file
    return None


def parse_user_file_upload(files: List[UploadFile]) -> UploadFile:
    """
    Parse through files upload by a user and return the UploadFile object
    that should be used to instantiate a peprs.Project instance.

    ```mermaid
    graph TD;
      A[User uploads files] --> B{Included `.yaml` file?}
      B -- Yes --> C[Init project using `file.yaml`]
      B -- No --> D{Included `.csv` file?}
      D -- No --> E[Return `400`]
      D -- Yes --> F[Init project from `csv`]
    ```
    """
    yaml_file = find_yaml_file_in_file_list(files)
    if yaml_file is not None:
        return yaml_file
    else:
        csv_file = find_csv_file_in_file_list(files)
        if csv_file is not None:
            return csv_file
        else:
            raise HTTPException(
                status_code=400, detail="No .yaml or .csv file was found in the upload."
            )


# PEP config settings that name other files to read
FILE_SETTINGS = {"sample_table", "subsample_table", "import", "imports"}


def load_uploaded_project(files: List[UploadFile]) -> peprs.Project:
    """
    Build a project from uploaded files. Nothing outside the upload may be read or
    written: filenames can't contain folders, and a config can only name files that
    were uploaded with it.
    """
    init_file = parse_user_file_upload(files)
    with tempfile.TemporaryDirectory() as dirpath:
        names = set()
        for file in files:
            name = file.filename
            if (
                not name
                or name in names
                or name in (".", "..")
                or name.startswith("~")
                or any(c in name for c in "/\\$\0")
            ):
                raise HTTPException(400, f"Invalid or repeated filename: '{name}'")
            names.add(name)
            with open(os.path.join(dirpath, name), "wb") as local_file:
                shutil.copyfileobj(file.file, local_file)

        if init_file.filename.endswith(".yaml"):
            check_config_files(dirpath, init_file.filename, names)
        return peprs.Project(os.path.join(dirpath, init_file.filename))


def check_config_files(dirpath: str, config_name: str, uploaded: set) -> None:
    """
    Check that a config, and every config it imports, names only uploaded files.

    This walks YAML nodes, not the loaded dict, so repeated keys are all seen.
    """
    to_check, checked = [config_name], set()
    while to_check:
        name = to_check.pop()
        if name in checked:
            continue
        checked.add(name)
        try:
            with open(os.path.join(dirpath, name), "rb") as f:
                root = yaml.compose(f, Loader=yaml.SafeLoader)
        except yaml.YAMLError:
            raise HTTPException(400, f"'{name}' is not a valid YAML file.")

        nodes, seen = [(root, None)], set()
        while nodes:
            node, setting = nodes.pop()
            if (id(node), setting) in seen:
                continue
            seen.add((id(node), setting))
            if isinstance(node, yaml.MappingNode):
                for key, value in node.value:
                    key_name = key.value if isinstance(key, yaml.ScalarNode) else None
                    nodes.append((key, setting))
                    nodes.append(
                        (value, key_name if key_name in FILE_SETTINGS else setting)
                    )
            elif isinstance(node, yaml.SequenceNode):
                nodes.extend((item, setting) for item in node.value)
            elif isinstance(node, yaml.ScalarNode) and setting:
                if node.tag == "tag:yaml.org,2002:null":
                    continue
                target = os.path.normpath(node.value)
                if target not in uploaded:
                    raise HTTPException(
                        400,
                        f"'{name}' uses '{node.value}' in {setting}, which was not "
                        "uploaded. Upload every file the config names, without folders.",
                    )
                if setting in ("import", "imports"):
                    to_check.append(target)
