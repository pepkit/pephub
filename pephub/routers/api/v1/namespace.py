import os
from typing import List, Literal, Optional, Union

import peprs
from dotenv import load_dotenv
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import JSONResponse
from pepdbagent import PEPDatabaseAgent
from pepdbagent.const import DEFAULT_LIMIT_INFO
from pepdbagent.exceptions import (
    NamespaceNotFoundError,
    ProjectAlreadyInFavorites,
    ProjectNotFoundError,
    ProjectNotInFavorites,
    ProjectUniqueNameError,
    UserNotFoundError,
)
from pepdbagent.models import (
    AnnotationList,
    Namespace,
    NamespaceStats,
    TarNamespaceModelReturn,
)
from typing_extensions import Annotated

from ....const import (
    ARCHIVE_URL_PATH,
    DEFAULT_TAG,
    MAX_LIST_LIMIT,
)
from ....dependencies import (
    get_db,
    get_namespace_access_list,
    get_namespace_info,
    get_pepdb_namespace_info,
    get_user_from_session_info,
    verify_user_can_write_namespace,
)
from ....helpers import load_uploaded_project
from ...models import (
    FavoriteRequest,
    NamespaceInfoReturnModel,
    ProjectJsonRequest,
    ProjectRawModel,
)

# peprs.const does not export these — they are PEP config schema strings.
NAME_KEY = "name"
DESC_KEY = "description"

# from bedms.const import AVAILABLE_SCHEMAS

load_dotenv()

namespaces = APIRouter(prefix="/api/v1/namespaces", tags=["namespace"])
namespace = APIRouter(prefix="/api/v1/namespaces/{namespace}", tags=["namespace"])


@namespace.get(
    "/",
    summary="Fetch details about a particular namespace.",
    response_model=Namespace,
)
def get_namespace(
    namespace_info: Namespace = Depends(get_namespace_info),
):
    """
    Fetch namespace. Returns a JSON representation of the namespace.

    Don't have a namespace?

    Use the following:

        namespace: databio
    """
    return namespace_info


@namespace.get(
    "/projects",
    summary="Fetch all projects inside a particular namespace.",
    response_model=AnnotationList,
)
def get_namespace_projects(
    namespace: str,
    agent: PEPDatabaseAgent = Depends(get_db),
    limit: int = Query(10, ge=0, le=MAX_LIST_LIMIT),
    offset: int = Query(0, ge=0),
    query: str = None,
    tag: str = None,
    admin_list: List[str] = Depends(get_namespace_access_list),
    order_by: Optional[
        Literal["update_date", "name", "submission_date", "stars"]
    ] = "update_date",
    order_desc: bool = False,
    filter_by: Annotated[
        Optional[Literal["submission_date", "last_update_date"]],
        "filter projects by submission or update date",
    ] = None,
    filter_start_date: Annotated[Optional[str], "Date format: YYYY/MM/DD"] = None,
    filter_end_date: Annotated[Optional[str], "Date format: YYYY/MM/DD"] = None,
    pep_type: Optional[Literal["pep", "pop"]] = None,
):
    """
    Fetch the projects for a particular namespace

    Don't have a namespace?

    Use the following:

        namespace: databio
    """
    # through a namespace for projects doesnt make sense
    # get projects in namespace
    if query is not None:
        search_result = agent.annotation.get(
            query=query,
            namespace=namespace,
            tag=tag,
            limit=limit,
            offset=offset,
            admin=admin_list,
            order_by=order_by,
            order_desc=order_desc,
            filter_by=filter_by,
            filter_start_date=filter_start_date,
            filter_end_date=filter_end_date,
            pep_type=pep_type,
        )
    else:
        search_result = agent.annotation.get(
            namespace=namespace,
            tag=tag,
            limit=limit,
            offset=offset,
            admin=admin_list,
            order_by=order_by,
            order_desc=order_desc,
            filter_by=filter_by,
            filter_start_date=filter_start_date,
            filter_end_date=filter_end_date,
            pep_type=pep_type,
        )

    return search_result


# url format based on:
# * github: https://docs.github.com/en/rest/repos/repos?apiVersion=2022-11-28#create-a-repository-for-the-authenticated-user
# * spotify: https://developer.spotify.com/documentation/web-api/reference-beta/#endpoint-create-playlist
@namespace.post(
    "/projects/files",
    summary="Create a PEP in the current namespace",
    dependencies=[Depends(verify_user_can_write_namespace)],
)
def create_pep(
    namespace: str,
    name: str = Form(...),
    is_private: bool = Form(False),
    tag: str = Form(DEFAULT_TAG),
    description: Union[str, None] = Form(None),
    pep_schema: str = Form(None),
    files: List[UploadFile] = File(
        None  # let the file upload be optional. dont send a file? We instantiate with blank
    ),
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Create a PEP for a particular namespace you have write access to.

    Don't know your namespace? Log in to see.
    """

    if files is not None:
        p = load_uploaded_project(files)
        p.name = name
        p.description = description
        try:
            agent.project.create(
                p,
                namespace=namespace,
                name=name,
                tag=tag,
                description=description,
                is_private=is_private,
                pep_schema=pep_schema or "databio/pep:2.1.0",
            )
        except ProjectUniqueNameError:
            raise HTTPException(
                detail=f"Project '{namespace}/{p.name}:{tag}' already exists in namespace",
                status_code=400,
            )
        return JSONResponse(
            content={
                "namespace": namespace,
                "name": name,
                "tag": tag,
                "registry_path": f"{namespace}/{name}:{tag}",
            },
            status_code=202,
        )
    # create a blank peprs.Project object with fake files
    else:
        raise HTTPException(
            detail="Project files were not provided",
            status_code=400,
        )


@namespace.post(
    "/projects/json",
    summary="Upload raw project to database.",
    dependencies=[Depends(verify_user_can_write_namespace)],
)
def upload_raw_pep(
    namespace: str,
    project_from_json: ProjectJsonRequest,
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Upload a raw project for a particular namespace you have write access to.

    Don't know your namespace? Log in to see.

    """
    try:
        is_private = project_from_json.is_private
        tag = project_from_json.tag
        overwrite = project_from_json.overwrite
        pep_schema = project_from_json.pep_schema or "databio/pep"
        pop = project_from_json.pop
        if hasattr(project_from_json, NAME_KEY):
            if project_from_json.name:
                name = project_from_json.name
            else:
                name = project_from_json.pep_dict.config.get(NAME_KEY)
        else:
            name = project_from_json.pep_dict.config.get(NAME_KEY)
        if hasattr(project_from_json, DESC_KEY):
            description = project_from_json.description
        else:
            description = project_from_json.pep_dict.config.get(DESC_KEY)

        # This configurations needed due to Issue #124 Should be removed in the future
        project_dict = ProjectRawModel(**project_from_json.pep_dict.model_dump())
        ff = project_dict.model_dump(by_alias=True)
        p_project = peprs.Project.from_dict(ff)

        # peprs.Project has no `namespace` attribute, so we set the registry name
        # in the config and pass `name` separately to agent.project.create.
        p_project.name = name
        p_project.description = description

    except Exception as e:
        raise HTTPException(
            detail=f"Incorrect raw project was provided. Couldn't initiate peprs object: {e}",
            status_code=417,
        )

    # Overwriting a project that is already a POP must not quietly turn it back
    # into an ordinary PEP, so keep the stored flag unless one was sent.
    # Namespaces and names are stored lowercase, so look it up that way.
    if pop is None:
        pop = False
        if overwrite and name:
            try:
                existing = agent.annotation.get(
                    namespace.lower(),
                    name.lower(),
                    tag,
                    admin=[namespace.lower()],
                ).results
                if existing:
                    pop = bool(existing[0].pop)
            except ProjectNotFoundError:
                pass

    try:
        agent.project.create(
            p_project,
            namespace=namespace,
            name=name,
            tag=tag,
            description=description,
            is_private=is_private,
            overwrite=overwrite,
            pep_schema=pep_schema,
            pop=pop,
        )
    except ProjectUniqueNameError:
        raise HTTPException(
            detail=f"Project '{namespace}/{name}:{tag}' already exists in namespace",
            status_code=400,
        )

    # pepdbagent before 0.13.2 drops the POP flag when it overwrites an existing
    # project (its `create` does not pass `pop` on to `_overwrite`), so set it
    # again here. Harmless on 0.13.2 and later, which keeps the flag itself.
    if pop:
        agent.project.update(
            update_dict={"pop": True},
            namespace=namespace.lower(),
            name=name.lower(),
            tag=tag,
        )

    return JSONResponse(
        content={
            "namespace": namespace,
            "name": name,
            "tag": tag,
            "registry_path": f"{namespace}/{name}:{tag}",
        },
        status_code=202,
    )


# favorites endpoints
@namespace.get(
    "/stars",
    summary="Get information about user favorite projects.",
    dependencies=[Depends(verify_user_can_write_namespace)],
    response_model=AnnotationList,
)
def get_user_stars(
    namespace: str,
    agent: PEPDatabaseAgent = Depends(get_db),
    access_list: List[str] = Depends(get_namespace_access_list),
):
    """
    Get information about user favorite projects.
    """
    favorites = agent.user.get_favorites(namespace=namespace)
    # A starred project can be private: starred before this was checked, made
    # private later, or in an organization the user has left
    favorites.results = [
        p
        for p in favorites.results
        if not p.is_private or p.namespace.lower() in access_list
    ]
    favorites.count = favorites.limit = len(favorites.results)
    return favorites


@namespace.post(
    "/stars",
    summary="Add project to favorites.",
    dependencies=[
        Depends(verify_user_can_write_namespace),
    ],
)
def add_to_stars(
    project: FavoriteRequest,
    namespace: str,
    agent: PEPDatabaseAgent = Depends(get_db),
    access_list: List[str] = Depends(get_namespace_access_list),
):
    """
    Add project to favorites
    """
    tag = project.tag or DEFAULT_TAG
    try:
        # Raises the same error for a private project as for a missing one
        agent.annotation.get(project.namespace, project.name, tag, admin=access_list)
    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"PEP '{project.namespace}/{project.name}:{tag}' not found.",
        )
    try:
        agent.user.add_project_to_favorites(
            namespace=namespace,
            project_namespace=project.namespace,
            project_name=project.name,
            project_tag=tag,
        )
        return JSONResponse(
            content={
                "namespace": namespace,
                "registry_path": f"{project.namespace}/{project.name}:{project.tag}",
                "message": "PEP was added to favorites.",
            },
            status_code=202,
        )
    except ProjectAlreadyInFavorites as _:
        raise HTTPException(
            status_code=400,
            detail="PEP already in favorites.",
        )


@namespace.delete(
    "/stars",
    summary="Delete project from favorites.",
    dependencies=[Depends(verify_user_can_write_namespace)],
)
def remove_from_stars(
    project: FavoriteRequest,
    namespace: str,
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Add project to favorites
    """
    try:
        agent.user.remove_project_from_favorites(
            namespace=namespace,
            project_namespace=project.namespace,
            project_name=project.name,
            project_tag=project.tag,
        )
        return JSONResponse(
            content={
                "message": "PEP was removed from favorites.",
                "namespace": namespace,
                "registry": f"{project.namespace}/{project.name}:{project.tag}",
            },
            status_code=202,
        )
    except ProjectNotInFavorites as _:
        raise HTTPException(
            status_code=400,
            detail="PEP not in favorites.",
        )


@namespaces.get(
    "",
    summary="Get information list of biggest namespaces",
    response_model=NamespaceInfoReturnModel,
)
def get_namespace_information(
    request: Request,
    page: int = Query(0, ge=0),
    page_size: int = Query(DEFAULT_LIMIT_INFO, ge=1, le=MAX_LIST_LIMIT),
    order_by: Literal[
        "number_of_projects",
        "number_of_schemas",
    ] = "number_of_projects",
) -> NamespaceInfoReturnModel:
    results = get_pepdb_namespace_info(
        page=page,
        page_size=page_size,
        order_by=order_by,
    )
    return NamespaceInfoReturnModel(
        **results.model_dump(), server=f"{str(request.base_url)}api/v1/schemas"
    )


@namespaces.get(
    "/stats",
    summary="Get statistics about each namespace",
    response_model=NamespaceStats,
)
def get_namespace_stats(
    agent: PEPDatabaseAgent = Depends(get_db),
    namespace: Optional[str] = None,
):
    try:
        return agent.namespace.stats(namespace=namespace)
    except NamespaceNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Namespace '{namespace}' not found.",
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Internal server error. Unexpected return value. Error: 500",
        )


@namespace.delete(
    "/",
    summary="Delete user projects and stars from pephub",
)
def remove_user(
    namespace: str,
    agent: PEPDatabaseAgent = Depends(get_db),
    user_name: str = Depends(get_user_from_session_info),
):
    """
    Delete user related projects and stars from pephub
    """
    if user_name != namespace:
        raise HTTPException(
            status_code=403,
            detail="Access denied. You can only delete your own namespace.",
        )
    try:
        agent.user.delete(namespace)
    except UserNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Namespace '{namespace}' not found.",
        )
    return JSONResponse(
        content={
            "message": f"Namespace {namespace} has been deleted.",
        },
        status_code=202,
    )


@namespace.get(
    "/archive",
    summary="Get metadata of all archived files of all projects in the namespace",
    response_model=TarNamespaceModelReturn,
)
def get_archive(namespace: str, agent: PEPDatabaseAgent = Depends(get_db)):

    result = agent.namespace.get_tar_info(namespace)

    for item in result.results:
        item.file_path = os.path.join(ARCHIVE_URL_PATH, item.file_path)

    return result


# @namespace.get(
#     "/standardizer-schemas",
#     summary="Get all available schemas from BEDMS",
# )
# async def get_schemas(namespace: str, agent: PEPDatabaseAgent = Depends(get_db)):

#     return AVAILABLE_SCHEMAS
