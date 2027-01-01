from typing import Dict, List, Optional, Union

from pepdbagent.const import DEFAULT_TAG
from pepdbagent.models import ListOfNamespaceInfo, Namespace, UpdateItems
from pydantic import BaseModel, ConfigDict, Field
from qdrant_client.models import ScoredPoint

from ..const import MAX_SEARCH_LIMIT, MAX_SEARCH_QUERY_LENGTH


class ProjectOptional(UpdateItems):
    # sample table is a list of JSON objects
    sample_table: Optional[List[dict]] = None
    project_config_yaml: Optional[str] = None
    subsample_tables: Optional[List[List[dict]]] = None
    # The project version the editor loaded, as `last_update_date` reports it.
    # Sent back on save so a stale editor cannot overwrite a newer version of
    # the project. Not the project digest: the digest covers only the sample
    # table, and pepdbagent does not recompute it on update.
    base_version: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class SearchQuery(BaseModel):
    query: str = Field(max_length=MAX_SEARCH_QUERY_LENGTH)
    limit: int = Field(100, ge=0, le=MAX_SEARCH_LIMIT)
    offset: int = Field(0, ge=0)
    # score_threshold: Optional[float] = DEFAULT_QDRANT_SCORE_THRESHOLD


class SearchReturnModel(BaseModel):
    query: str
    results: List[ScoredPoint]
    namespace_hits: List[Namespace]
    limit: int
    offset: int
    total: int


class RawValidationQuery(BaseModel):
    project_config: str
    sample_table: Optional[str] = None


class TokenExchange(BaseModel):
    code: str
    client_redirect_uri: Optional[str] = None


class ForkRequest(BaseModel):
    fork_to: str
    # Left out, the fork keeps the original project's name and tag.
    fork_name: Optional[str] = None
    fork_tag: Optional[str] = None
    fork_description: Optional[str] = None
    is_private: Optional[bool] = None


class FavoriteRequest(BaseModel):
    namespace: str
    name: str
    tag: Optional[str] = DEFAULT_TAG


class InitializeDeviceCodeResponse(BaseModel):
    device_code: str
    auth_url: str


class GitHubAppConfig(BaseModel):
    client_id: str
    client_secret: str
    base_uri: str
    redirect_uri: str


class JWTDeviceTokenResponse(BaseModel):
    jwt_token: str
    refresh_token: Optional[str] = None


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class RefreshTokenResponse(BaseModel):
    jwt_token: str
    refresh_token: str


class ProjectRawModel(BaseModel):
    config: dict
    subsamples: Optional[list] = None
    samples: list[dict]

    model_config = ConfigDict(populate_by_name=True)


class ProjectHistoryResponse(BaseModel):
    config: str
    subsamples: Optional[list] = None
    samples: list[dict]

    model_config = ConfigDict(populate_by_name=True)


class ProjectRawRequest(BaseModel):
    config: dict
    subsamples: Optional[List[List[dict]]] = None
    samples: List[dict]

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class ProjectJsonRequest(BaseModel):
    pep_dict: ProjectRawRequest
    name: Optional[str] = None
    description: Optional[str] = None
    is_private: bool = False
    tag: str = DEFAULT_TAG
    overwrite: bool = False
    pep_schema: Optional[str] = None
    pop: Optional[bool] = None


class RevokeRequest(BaseModel):
    last_five_chars: str


class DeveloperKey(BaseModel):
    key: str
    created_at: str
    expires: str


class VersionResponseModel(BaseModel):
    pephub_version: str
    peprs_version: str
    python_version: str
    fastapi_version: str
    pepdbagent_version: str
    api_version: int


class BaseEndpointResponseModel(VersionResponseModel):
    message: str


class ServiceType(BaseModel):
    group: str
    artifact: str
    version: str


class Organization(BaseModel):
    name: str
    url: str


class ServiceInfo(BaseModel):
    """GA4GH service-info: what this server is."""

    id: str
    name: str
    type: ServiceType
    organization: Organization
    version: str


class SamplesResponseModel(BaseModel):
    count: int
    items: list


class ConfigResponseModel(BaseModel):
    config: str


class SchemaCreateRequest(BaseModel):
    name: str
    description: Optional[str] = None
    schema: str


class SchemaUpdateRequest(BaseModel):
    description: Optional[str] = None
    schema: Optional[str] = None


class SchemaGroupCreateRequest(BaseModel):
    name: str
    description: Optional[str] = None


class SchemaGroupUpdateRequest(BaseModel):
    description: Optional[str] = None


class SchemaGroupAssignRequest(BaseModel):
    group: str


class SchemaGetResponse(BaseModel):
    schema: str
    description: Optional[str] = None
    last_update_date: str = ""
    submission_date: str = ""


class StandardizerResponse(BaseModel):
    results: dict = {}


# Schemas:
class NewSchemaVersionModel(BaseModel):
    """
    Model for creating a new schema version from json
    """

    contributors: str = None
    release_notes: str = None
    tags: Optional[Union[List[str], str, Dict[str, str], List[Dict[str, str]]]] = (
        None,
    )
    version: str
    schema_value: dict


class NewSchemaRecordModel(NewSchemaVersionModel):
    """
    Model for creating a new schema record from json
    """

    schema_name: str
    description: str = None
    maintainers: str = None
    lifecycle_stage: str = None
    private: bool = False


class SchemaVersionTagAddModel(BaseModel):
    """
    Model for adding a tag to a schema version
    """

    tag: Optional[Union[List[str], str, Dict[str, str], List[Dict[str, str]]]] = None


class NamespaceInfoReturnModel(ListOfNamespaceInfo):
    server: str
