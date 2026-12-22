import importlib.metadata
import logging
import os
from platform import python_version
from secrets import token_hex

import pandas as pd
from fastapi import __version__ as fastapi_version
from pepdbagent import __version__ as pepdbagent_version

from ._version import __version__ as pephub_version

# peprs has no __version__ attribute and no PEP_LATEST_VERSION constant.
PEP_LATEST_VERSION = "2.1.0"

PKG_NAME = "pephub"
DATA_REPO = "https://github.com/pepkit/data.pephub.git"

peprs_version = "UNKNOWN"

try:
    peprs_version = importlib.metadata.version("peprs")
except importlib.metadata.PackageNotFoundError:
    pass

ALL_VERSIONS = {
    "pephub_version": pephub_version,
    "peprs_version": peprs_version,
    "python_version": python_version(),
    "fastapi_version": fastapi_version,
    "pepdbagent_version": pepdbagent_version,
    "api_version": 1,
}

DEFAULT_PORT = "80"
DEFAULT_POSTGRES_HOST = "0.0.0.0"
DEFAULT_POSTGRES_USER = "postgres"
DEFAULT_POSTGRES_PASSWORD = "docker"
DEFAULT_POSTGRES_PORT = 5432
DEFAULT_POSTGRES_DB = "pephub"

DEFAULT_QDRANT_HOST = "localhost"
DEFAULT_QDRANT_PORT = 6333
DEFAULT_QDRANT_COLLECTION_NAME = "pephub"


BLANK_PEP_CONFIG = {
    "pep_version": PEP_LATEST_VERSION,
    "sample_table": "sample_table.csv",
}
BLANK_PEP_SAMPLES = [
    {
        "sample_name": "sample1",
        "fastq_1": "sample1_R1.fastq.gz",
        "fastq_2": "sample1_R2.fastq.gz",
    },
    {
        "sample_name": "sample2",
        "fastq_1": "sample2_R1.fastq.gz",
        "fastq_2": "sample2_R2.fastq.gz",
    },
    {
        "sample_name": "sample3",
        "fastq_1": "sample3_R1.fastq.gz",
        "fastq_2": "sample3_R2.fastq.gz",
    },
]
BLANK_PEP_SAMPLE_TABLE = pd.DataFrame(
    BLANK_PEP_SAMPLES, columns=["sample_name", "fastq_1", "fastq_2"]
).to_csv(index=False)

# https://arxiv.org/abs/2210.07316
# figure 4
# great speed to accuracy tradeoff
DENSE_ENCODER_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
SPARSE_ENCODER_MODEL = "prithivida/Splade_PP_en_v2"

EIDO_TEMPLATES_DIRNAME = "templates/eido"
EIDO_TEMPLATES_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), EIDO_TEMPLATES_DIRNAME
)

BASE_TEMPLATES_DIRNAME = "templates/base"
BASE_TEMPLATES_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), BASE_TEMPLATES_DIRNAME
)

STATICS_DIRNAME = "static"
STATICS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), STATICS_DIRNAME)

EIDO_DIRNAME = "eido_validator"
EIDO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), EIDO_DIRNAME)

SPA_PATH = "web/dist"

TAGS_METADATA = [
    {"name": "root", "description": "Base route for API."},
    {
        "name": "namespace",
        "description": "Manage and obtain information about a particular namespace",
    },
    {
        "name": "project",
        "description": "Manage and obtain information about a particular project or PEP.",
    },
]


# SAMPLE_CONVERSION_FUNCTIONS = {
#     "json": lambda x: x.to_json(),
#     "csv": lambda x: x.to_csv(index=False),
#     "latex": lambda x: x.to_latex(),
#     "txt": lambda x: x.to_string(),
# }

VALID_UPDATE_KEYS = [
    "name",
    "is_private",
    "tag",
    "private",
    "description",
    "pep_schema",
    "pop",
]


LOG_LEVEL_MAP = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}

# Most items one call can ask for. The caller pages for more.
MAX_LIST_LIMIT = 1000  # lists
MAX_SEARCH_LIMIT = 100  # search
MAX_SEARCH_QUERY_LENGTH = 1000  # characters

JWT_SECRET = "0" * 64 if os.getenv("PH_DEV_MODE") is not None else token_hex(32)
JWT_EXPIRATION = 4320  # 3 days in minutes
JWT_EXPIRATION_SECONDS = JWT_EXPIRATION * 60  # seconds
MAX_NEW_KEYS = 5

AUTH_CODE_EXPIRATION = 5 * 60  # seconds

CALLBACK_ENDPOINT = "/auth/callback"

DEFAULT_PEP_SCHEMA = "databio/pep:2.1.0"
DEFAULT_TAG = "default"

# DEFAULT_QDRANT_SCORE_THRESHOLD = (
#     0.72  # empirical value, highly dependent on the model used
# )

DEFAULT_QDRANT_SCORE_THRESHOLD = 0.15

ARCHIVE_URL_PATH = "https://cloud2.databio.org/pephub/"

MAX_PROCESSED_PROJECT_SIZE = 20000

MAX_STANDARDIZED_PROJECT_SIZE = 100

BEDMS_REPO_URL = "databio/attribute-standardizer-model6"
