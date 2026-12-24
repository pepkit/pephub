"""
Make a schema from a user safe to validate with.

peprs opens whatever `imports` names, and looks for the files a `tangible` list
points to. On a server, a user's schema must not choose what is opened.
"""

import json
import os
import re
from urllib.parse import urlsplit

import requests
import yaml
from pepdbagent import PEPDatabaseAgent

# The one other site a schema may import from, fetched by the server
SCHEMA_HOST = "schema.databio.org"
# This PEPhub's own schemas are read from the database instead
OWN_HOST = urlsplit(os.getenv("BASE_URI") or "").netloc
OWN_SCHEMA_PATH = r"/api/v1/schemas/([^/]+)/([^/]+)/versions/([^/]+)(?:/file)?/?"

MAX_SCHEMAS = 20  # one schema and everything it imports


def write_safe_schema(schema: dict, dirpath: str, agent: PEPDatabaseAgent) -> str:
    """
    Write a schema, and every schema it imports, into a folder, without the parts
    that make peprs open or look for other files.

    :param schema: schema from a user
    :param dirpath: empty folder to write to
    :param agent: database agent, to read schemas saved on this PEPhub
    :return: path of the schema to give to peprs
    """
    schemas = [schema]
    # The list grows while it is read, as imported schemas can import others
    for number, item in enumerate(schemas):
        if not isinstance(item, dict):
            raise ValueError("Schema must parse to a YAML mapping")
        item = json.loads(json.dumps(item, default=str))

        imports = item.pop("imports", None) or []
        if not isinstance(imports, list):
            raise ValueError("'imports' must be a list of schema URLs")
        if len(schemas) + len(imports) > MAX_SCHEMAS:
            raise ValueError(f"A schema can import at most {MAX_SCHEMAS - 1} others")
        item["imports"] = []
        for url in imports:
            item["imports"].append(os.path.join(dirpath, f"{len(schemas)}.json"))
            schemas.append(read_imported_schema(str(url), agent))

        # The files are on the user's computer, so the server can't check them
        for level in (item, _sample_schema(item)):
            level.pop("tangible", None)
            level.pop("files", None)

        with open(os.path.join(dirpath, f"{number}.json"), "w") as f:
            json.dump(item, f)
    return os.path.join(dirpath, "0.json")


def read_imported_schema(url: str, agent: PEPDatabaseAgent) -> dict:
    """
    Read a schema that another schema imports, if it is on a site we allow.
    """
    parts = urlsplit(url)
    if parts.scheme in ("http", "https"):
        own_schema = re.fullmatch(OWN_SCHEMA_PATH, parts.path)
        if parts.netloc == OWN_HOST and own_schema:
            return agent.schema.get(*own_schema.groups())
        if parts.netloc == SCHEMA_HOST:
            # A redirect could lead anywhere
            response = requests.get(
                f"https://{SCHEMA_HOST}{parts.path}",
                timeout=10,
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError(f"Could not read the imported schema '{url}'")
            return yaml.safe_load(response.content)
    raise ValueError(
        f"Schema imports '{url}', but PEPhub only imports schemas saved on PEPhub "
        "or schema.databio.org"
    )


def _sample_schema(schema: dict) -> dict:
    """The part of a schema that describes one sample, or an empty dict."""
    for key in ("properties", "samples", "items"):
        schema = schema.get(key)
        if not isinstance(schema, dict):
            return {}
    return schema
