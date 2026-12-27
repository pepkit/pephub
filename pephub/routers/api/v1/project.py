import logging
from typing import Annotated, Any, Dict, List, Literal, Optional, Union

import numpy as np
import pandas as pd
import peprs
import yaml
from dotenv import load_dotenv
from fastapi import APIRouter, Body, Depends, Query
from fastapi.exceptions import HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pepdbagent import PEPDatabaseAgent
from pepdbagent.exceptions import (
    HistoryBrokenError,
    HistoryNotFoundError,
    ProjectNotFoundError,
    ProjectUniqueNameError,
    SampleAlreadyExistsError,
    SampleAlreadyInView,
    SampleNotFoundError,
    SampleNotInViewError,
    ViewAlreadyExistsError,
    ViewNotFoundError,
)
from pepdbagent.models import (
    AnnotationList,
    AnnotationModel,
    CreateViewDictModel,
    HistoryAnnotationModel,
    ProjectViews,
)
from peprs.const import SAMPLE_RAW_DICT_KEY

from ....const import (
    MAX_PROCESSED_PROJECT_SIZE,
)

# from ....const import SAMPLE_CONVERSION_FUNCTIONS
from ....dependencies import (
    DEFAULT_TAG,
    get_config,
    get_db,
    get_namespace_access_list,
    get_project,
    get_project_annotation,
    get_subsamples,
    get_user_from_session_info,
    verify_user_can_fork,
    verify_user_can_read_project,
    verify_user_can_write_namespace,
)
from ....helpers import zip_conv_result, zip_pep
from ....telltale_app import server_error
from ...models import (
    ConfigResponseModel,
    ForkRequest,
    ProjectHistoryResponse,
    ProjectOptional,
    ProjectRawModel,
    ProjectRawRequest,
    SamplesResponseModel,
)
from .helpers import verify_updated_project

# from bedms import AttrStandardizer

_LOGGER = logging.getLogger(__name__)

load_dotenv()

projects = APIRouter(
    prefix="/api/v1/projects",
    tags=["projects"],
)
project = APIRouter(
    prefix="/api/v1/projects/{namespace}/{project}",
    tags=["project"],
    dependencies=[Depends(verify_user_can_read_project)],
)


@projects.get(
    "",
    summary="Get list of annotations for list of projects",
    response_model=AnnotationList,
)
def get_namespace_projects_list(
    namespace_access: List[str] = Depends(get_namespace_access_list),
    agent: PEPDatabaseAgent = Depends(get_db),
    registry_paths: Annotated[str, Query()] = None,
):
    paths = registry_paths.split(",") if registry_paths else None
    if paths is None:
        raise HTTPException(
            status_code=400,
            detail="Please provide a list of registry paths to fetch annotations for.",
        )
    return agent.annotation.get_by_rp_list(registry_paths=paths, admin=namespace_access)


@project.get(
    "",
    summary="Fetch a PEP",
    response_model=ProjectRawRequest,
    response_model_by_alias=False,
)
def get_a_pep(
    proj: dict = Depends(get_project),
):
    """
    Fetch a PEP from a certain namespace

    Don't have a namespace or project?

    Use the following:

        project: example
        namespace: databio

    """
    try:
        raw_project = ProjectRawModel(**proj)
        return raw_project
    except Exception:
        raise HTTPException(500, "Unexpected project error!")


def _project_version(
    agent: PEPDatabaseAgent,
    namespace: str,
    name: str,
    tag: Optional[str],
    admins: Optional[list],
) -> Optional[str]:
    """A token that identifies the stored version of a project.

    `last_update_date` is used, and not the project digest: pepdbagent only
    recomputes the digest when a project is created or overwritten, so the
    digest does not change when a project is updated through this endpoint,
    and a guard built on it would never fire.
    """
    return (
        agent.annotation.get(namespace, name, tag, admin=admins)
        .results[0]
        .last_update_date
    )


@project.patch(
    "",
    summary="Update a PEP",
)
def update_pep(
    namespace: str,
    project: str,
    updated_project: ProjectOptional,
    tag: Optional[str] = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
    user_name: Optional[str] = Depends(get_user_from_session_info),
):
    """
    Update a PEP from a certain namespace

    Don't have a namespace or project?

    Use the following:

        project: example
        namespace: databio
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="You do not have permission to update this project.",
            status_code=401,
        )

    # `base_version` is the version of the project the caller's copy was loaded
    # with. If the project has changed since, the caller would overwrite work
    # it never saw, so refuse instead.
    if updated_project.base_version:
        try:
            current_version = _project_version(
                agent, namespace, project, tag, list_of_admins
            )
        except (ProjectNotFoundError, IndexError):
            raise HTTPException(
                detail=f"PEP '{namespace}/{project}:{tag}' does not exist in database.",
                status_code=404,
            )
        if current_version != updated_project.base_version:
            raise HTTPException(
                detail=(
                    "This project changed since you opened it, so saving would "
                    "undo those changes. Reload the project to see the current "
                    "version. Your unsaved edits here will be lost, so copy "
                    "anything you still need first."
                ),
                status_code=409,
            )

    # run the validation if either the sample table or project config is updated
    if any(
        [
            updated_project.project_config_yaml,
            updated_project.sample_table,
            updated_project.subsample_tables,
        ]
    ):
        new_project = verify_updated_project(updated_project)
    else:
        new_project = None

    update_dict = updated_project.model_dump(
        exclude_unset=True,
        exclude={
            "sample_table",
            "project_config_yaml",
            "subsample_tables",
            "base_version",
        },
    )
    if new_project:
        update_dict.update(project=new_project)
        try:
            new_name = new_project.name or project
        except NotImplementedError:
            new_name = new_project.name = project
    else:
        new_name = project
    agent.project.update(
        update_dict=update_dict,
        namespace=namespace,
        name=project,
        tag=tag,
        user=user_name,
    )

    # fetch latest name and tag
    tag = updated_project.tag or tag

    # The version of what is now stored, so an open editor can keep saving
    # without reloading the whole project.
    try:
        new_version = _project_version(agent, namespace, new_name, tag, list_of_admins)
    except (ProjectNotFoundError, IndexError):
        new_version = None

    return JSONResponse(
        content={
            "message": "PEP updated",
            "registry": f"{namespace}/{new_name}:{tag}",
            "api_endpoint": f"/api/v1/namespaces/{namespace}/{new_name}?tag={tag}",
            "version": new_version,
            "project": updated_project.model_dump(),
        },
        status_code=202,
    )


@project.delete(
    "",
    summary="Delete a PEP",
    dependencies=[Depends(verify_user_can_write_namespace)],
)
def delete_a_pep(
    namespace: str,
    project: str,
    tag: Optional[str] = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Delete a PEP from a certain namespace
    """
    proj = agent.project.exists(namespace, project, tag=tag)

    if not proj:
        raise HTTPException(
            status_code=404, detail=f"Project {namespace}/{project}:{tag} not found"
        )

    try:
        agent.project.delete(namespace, project, tag=tag)
        return JSONResponse(
            content={
                "message": "PEP deleted.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )

    except Exception as e:
        server_error(e, "delete_a_pep")
        raise HTTPException(
            status_code=400,
            detail=f"Could not delete PEP. Server error: {e}",
        )


@project.get("/samples", response_model=Union[SamplesResponseModel, str, list, dict])
def get_pep_samples(
    proj: dict = Depends(get_project),
    format: Optional[Union[Literal["basic", "csv", "yaml", "json"], None]] = None,
    raw: Optional[bool] = True,
):
    """
    Get samples from a certain project and namespace

    Don't have a namespace or project?

    Use the following:

        project: example
        namespace: databio


    To convert project use format parameter. Available formats are: basic, csv, yaml, json
    """

    AVALIABLE_FORMATS = ["basic", "csv", "yaml", "json"]

    if format:
        if format not in AVALIABLE_FORMATS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid format '{format}'. Valid formats are: {AVALIABLE_FORMATS}",
            )

        if isinstance(proj, dict):
            if len(proj[SAMPLE_RAW_DICT_KEY]) > MAX_PROCESSED_PROJECT_SIZE:
                raise HTTPException(
                    status_code=400,
                    detail=f"Project is too large. View raw samples, or create a view. Limit is {MAX_PROCESSED_PROJECT_SIZE} samples.",
                )
            proj = peprs.Project.from_dict(proj)

        if format == "json":
            return {
                "samples": [sample.to_dict() for sample in proj.samples],
            }
        elif format == "csv":
            return PlainTextResponse(proj.to_csv_string())
        elif format == "yaml":
            return PlainTextResponse(proj.to_yaml_string())
        elif format == "basic":
            return proj.to_dict()

    if raw:
        df = pd.DataFrame(proj[SAMPLE_RAW_DICT_KEY])
        return SamplesResponseModel(
            count=df.shape[0],
            items=df.replace({np.nan: None}).to_dict(orient="records"),
        )
    if isinstance(proj, dict):
        if len(proj[SAMPLE_RAW_DICT_KEY]) > MAX_PROCESSED_PROJECT_SIZE:
            raise HTTPException(
                status_code=400,
                detail=f"Project is too large. View raw samples, or create a view. Limit is {MAX_PROCESSED_PROJECT_SIZE} samples.",
            )
        proj = peprs.Project.from_dict(proj)
    return [sample.to_dict() for sample in proj.samples]


@project.get("/config", summary="Get project configuration file")
def get_pep_config(
    config: dict = Depends(get_config),
):
    """
    Get project configuration file from a certain project and namespace

    Use the following:

        project: example
        namespace: databio
        tag: default
    """
    return ConfigResponseModel(
        config=yaml.dump(config, sort_keys=False),
    )


@project.get(
    "/samples/{sample_name}",
    summary="Get a particular sample",
)
def get_sample(
    namespace: str,
    project: str,
    sample_name: str,
    tag: Optional[str] = DEFAULT_TAG,
    raw: Optional[bool] = True,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
    proj_annotation: AnnotationModel = Depends(get_project_annotation),
):
    """
    Get a particular sample from a certain project and namespace

    Don't have a sample name, namespace, or project?

    Use the following:

        sample_name: 4-1_11102016
        project: example
        namespace: databio
    """
    if proj_annotation.is_private and namespace not in list_of_admins:
        raise HTTPException(
            detail="Project does not exist.",
            status_code=404,
        )
    try:
        if raw:
            sample_dict = agent.sample.get(
                namespace, project, tag=tag, sample_name=sample_name, raw=True
            )
        else:
            sample_dict = agent.sample.get(
                namespace, project, tag=tag, sample_name=sample_name, raw=False
            ).to_dict()

        return sample_dict
    except SampleNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Sample '{sample_name}' not found in project '{namespace}/{project}:{tag}'",
        )


@project.patch(
    "/samples/{sample_name}",
    summary="Update particular sample in a project",
)
def update_sample(
    namespace: str,
    project: str,
    sample_name: str,
    tag: Optional[str] = DEFAULT_TAG,
    update_dict: dict = Body(...),
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Update a particular sample from a certain project and namespace.
    """
    if namespace not in list_of_admins:
        raise HTTPException(
            detail="Sample does not exist, or you do not have permission to update this sample.",
            status_code=404,
        )
    try:
        agent.sample.update(
            namespace,
            name=project,
            tag=tag,
            sample_name=sample_name,
            update_dict=update_dict,
        )
        return JSONResponse(
            content={
                "message": "Sample updated.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )
    except SampleNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Sample does not exist, or you do not have permission to update this sample.",
        )


@project.post(
    "/samples/{sample_name}",
    summary="Upload sample to a project",
)
def upload_sample(
    namespace: str,
    project: str,
    tag: Optional[str] = DEFAULT_TAG,
    sample_dict: dict = Body(...),
    overwrite: Optional[bool] = False,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Upload a particular sample to a certain project and namespace.
    """
    if namespace not in list_of_admins:
        raise HTTPException(
            detail="You do not have permission to upload this sample.",
            status_code=401,
        )
    try:
        agent.sample.add(
            namespace,
            name=project,
            tag=tag,
            sample_dict=sample_dict,
            overwrite=overwrite,
        )
        return JSONResponse(
            content={
                "message": "Sample uploaded successfully.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )

    except SampleAlreadyExistsError:
        raise HTTPException(
            status_code=409,
            detail="Sample already exists in project. Use 'overwrite' parameter to overwrite.",
        )

    except Exception as exc:
        server_error(exc, "upload_sample")
        raise HTTPException(
            status_code=400,
            detail="Could not upload sample. Server error!",
        )


@project.delete(
    "/samples/{sample_name}",
    summary="Delete sample from the project",
)
def delete_sample(
    namespace: str,
    project: str,
    sample_name: str,
    tag: Optional[str] = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Delete a particular sample from a certain project and namespace.
    """
    if namespace not in list_of_admins:
        raise HTTPException(
            detail="You do not have permission to delete this sample.",
            status_code=401,
        )
    try:
        agent.sample.delete(namespace, name=project, tag=tag, sample_name=sample_name)
        return JSONResponse(
            content={
                "message": "Sample deleted successfully.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )
    except SampleNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Sample not found in project.",
        )
    except Exception as exc:
        server_error(exc, "delete_sample")
        raise HTTPException(
            status_code=400,
            detail="Could not delete sample. Server error!",
        )


@project.get("/subsamples", response_model=SamplesResponseModel)
def get_subsamples_endpoint(
    subsamples: list = Depends(get_subsamples),
    download: bool = False,
):
    """
    Get subsamples from a certain project and namespace

    Don't have a namespace, or project?

    Use the following:

        project: example
        namespace: databio
    """

    if subsamples:
        try:
            subsamples = pd.DataFrame(
                subsamples[0]
            )  # TODO: update this enpoint, so that it has access to all subsample tables
        except IndexError:
            subsamples = pd.DataFrame()
        if download:
            return subsamples.to_csv()
        else:
            return SamplesResponseModel(
                count=subsamples.shape[0],
                items=subsamples.to_dict(orient="records"),
            )

    else:
        return SamplesResponseModel(
            count=0,
            items=[],
        )


@project.get("/convert")
def convert_pep(
    proj: dict = Depends(get_project),
    filter: Optional[str] = "basic",
    format: Optional[str] = "plain",
):
    """
    Convert a PEP to a specific format. Supported filters are: basic, csv, yaml,
    yaml-samples, json.

    Don't have a namespace, or project?

    Use the following:

        project: example
        namespace: databio

    Available filters:
    - basic: returns the project in yaml format
    - csv: returns the project in csv format
    - yaml: returns the project in yaml format
    - json: returns the project in json format
    - json-samples: returns the project in json format

    """
    # default to basic
    if filter is None:
        filter = "basic"

    # eido filter infrastructure is not in peprs; emulate the previously supported
    # filters using peprs Project conversion methods.
    available_filters = ["basic", "csv", "yaml", "yaml-samples", "json"]
    if filter not in available_filters:
        raise HTTPException(
            400, f"Unknown filter '{filter}'. Available filters: {available_filters}"
        )

    peprs_project = peprs.Project.from_dict(proj)

    if filter == "basic":
        conv_result = {"project_config.yaml": peprs_project.to_yaml_string()}
    elif filter == "csv":
        conv_result = {"sample_table.csv": peprs_project.to_csv_string()}
    elif filter in ("yaml", "yaml-samples"):
        conv_result = {"sample_table.yaml": peprs_project.to_yaml_string()}
    else:  # json
        conv_result = {"project.json": peprs_project.to_json_string()}

    if format == "plain":
        return_str = "\n".join([conv_result[k] for k in conv_result])
        resp_obj = PlainTextResponse(return_str)
    elif format == "json":
        resp_obj = JSONResponse(conv_result)
    else:
        resp_obj = zip_conv_result(conv_result)  # returns zip file in Response() object

    return resp_obj


@project.get("/zip", response_class=FileResponse)
def zip_pep_for_download(proj: Dict[str, Any] = Depends(get_project)):
    """
    Zip a pep

    Don't have a namespace, or project?

    Use the following:

        project: example
        namespace: databio

    """
    return zip_pep(proj)


@project.post(
    "/forks",
    summary="Fork project to user namespace.",
    dependencies=[Depends(verify_user_can_fork)],
)
def fork_pep_to_namespace(
    fork_request: ForkRequest,
    proj_annotation: AnnotationModel = Depends(get_project_annotation),
    agent: PEPDatabaseAgent = Depends(get_db),
    description: Optional[str] = None,
    private: Optional[bool] = None,
):
    """
    Fork a project for a particular namespace you have write access to.

    Don't know your namespace and/project? Log in to see.

    The fork's name, tag, description and privacy come from the request body.
    `description` and `private` are also accepted as query parameters, for
    older clients; the body wins when both are given.
    """
    fork_to = fork_request.fork_to
    # Names and tags are stored lowercase, so report back what was stored.
    fork_name = (fork_request.fork_name or proj_annotation.name).lower()
    fork_tag = (fork_request.fork_tag or DEFAULT_TAG).lower()

    fork_description = fork_request.fork_description
    if fork_description is None:
        fork_description = description
    if fork_description is None:
        fork_description = proj_annotation.description

    fork_is_private = fork_request.is_private
    if fork_is_private is None:
        fork_is_private = private
    asked_for_private = bool(fork_is_private)
    # A fork of a private project stays private, whatever was asked for: making
    # it public here would publish a project its owner kept private. The reply
    # reports the privacy the fork actually got, so a caller who asked for
    # public is told it was kept private instead.
    fork_is_private = asked_for_private or bool(proj_annotation.is_private)
    forced_private = fork_is_private and not asked_for_private

    try:
        agent.project.fork(
            original_namespace=proj_annotation.namespace,
            original_name=proj_annotation.name,
            original_tag=proj_annotation.tag,
            fork_namespace=fork_to,
            fork_name=fork_name,
            fork_tag=fork_tag,
            description=fork_description,
            private=fork_is_private,
        )

    except ProjectUniqueNameError as _:
        raise HTTPException(
            status_code=400,
            detail=f"Project '{fork_to}/{fork_name}:{fork_tag}' already exists in namespace",
        )

    message = "PEP forked"
    if forced_private:
        message = (
            "PEP forked, and kept private because the project it was forked "
            "from is private"
        )

    return JSONResponse(
        content={
            "namespace": fork_to,
            "project_name": fork_name,
            "tag": fork_tag,
            "registry_path": f"{fork_to}/{fork_name}:{fork_tag}",
            "is_private": fork_is_private,
            "forced_private": forced_private,
            "message": message,
        },
        status_code=202,
    )


@project.get("/annotation", response_model=AnnotationModel)
def get_project_annotation(
    proj_annotation: AnnotationModel = Depends(get_project_annotation),
):
    """
    Get project annotation from a certain project and namespace
    """
    return proj_annotation


#### Views ####
@project.get(
    "/views",
    summary="get list of views for a project",
    tags=["views"],
    response_model=ProjectViews,
)
def get_views(
    namespace: str,
    project: str,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
):
    return agent.view.get_views_annotation(namespace, project, tag=tag)


@project.get(
    "/views/{view}",
    summary="Fetch a project view",
    response_model=Union[ProjectRawModel, dict],
    tags=["views"],
)
def get_view_of_the_project(
    namespace: str,
    project: str,
    view: str,
    tag: str = DEFAULT_TAG,
    raw: bool = True,
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Fetch a view of the project.
    """
    try:
        if raw:
            return ProjectRawModel(
                **agent.view.get(
                    namespace=namespace,
                    name=project,
                    view_name=view,
                    tag=tag,
                    raw=raw,
                )
            )
        else:
            return agent.view.get(
                namespace=namespace,
                name=project,
                view_name=view,
                tag=tag,
                raw=raw,
            ).to_dict()
    except ViewNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"View '{view}' not found in project '{namespace}/{project}:{tag}'",
        )


@project.post(
    "/views/{view}",
    summary="Create a view",
    tags=["views"],
)
def create_view_of_the_project(
    namespace: str,
    project: str,
    view: str,
    tag: str = DEFAULT_TAG,
    description: str = "",
    sample_names: List[str] = None,
    no_fail: bool = False,
    namespace_access_list: List[str] = Depends(get_namespace_access_list),
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Create a view of the project.
    """
    if namespace not in namespace_access_list:
        raise HTTPException(
            detail="You do not have permission to create this view.",
            status_code=401,
        )
    try:
        agent.view.create(
            view_name=view,
            no_fail=no_fail,
            description=description,
            view_dict=CreateViewDictModel(
                project_namespace=namespace,
                project_name=project,
                project_tag=tag,
                sample_list=sample_names,
            ),
        )
    except SampleNotFoundError as e:
        raise HTTPException(
            status_code=404,
            detail=f"Sample '{e}' not found in project '{namespace}/{project}:{tag}'",
        )
    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{namespace}/{project}:{tag}' not found",
        )
    except ViewAlreadyExistsError as e:
        _LOGGER.error(f"Could not create view. Error: {e}")
        raise HTTPException(
            status_code=409,
            detail="A view with this name already exists in the project.",
        )
    return JSONResponse(
        content={
            "message": "View created successfully.",
            "registry": f"{namespace}/{project}:{tag}",
        },
        status_code=202,
    )


@project.get(
    "/views/{view}/zip",
    summary="Zip a view",
    tags=["views"],
    response_class=FileResponse,
)
def zip_view_of_the_view(
    namespace: str,
    project: str,
    view: str,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
):
    """
    Zip a view of the project.
    """
    return zip_pep(
        agent.view.get(
            namespace=namespace,
            name=project,
            view_name=view,
            tag=tag,
            raw=False,
        )
    )


@project.post(
    "/views/{view}/{sample_name}",
    summary="Add sample to the view",
    tags=["views"],
)
def add_sample_to_view(
    namespace: str,
    project: str,
    view: str,
    sample_name: str,
    tag: str = DEFAULT_TAG,
    namespace_access_list: List[str] = Depends(get_namespace_access_list),
    agent: PEPDatabaseAgent = Depends(get_db),
):
    if namespace not in namespace_access_list:
        raise HTTPException(
            detail="You do not have permission to add sample to this view.",
            status_code=401,
        )
    try:
        agent.view.add_sample(
            namespace=namespace,
            name=project,
            tag=tag,
            view_name=view,
            sample_name=sample_name,
        )
    except SampleAlreadyInView:
        raise HTTPException(
            status_code=409,
            detail=f"Sample '{sample_name}' already in view '{view}'",
        )
    except SampleNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Sample '{sample_name}' not found in project '{namespace}/{project}:{tag}'",
        )
    return JSONResponse(
        content={
            "message": "Sample added to view successfully.",
            "registry": f"{namespace}/{project}:{tag}",
        },
        status_code=202,
    )


@project.delete(
    "/views/{view}/{sample_name}",
    summary="Delete sample from the view",
    tags=["views"],
)
def delete_sample_from_view(
    namespace: str,
    project: str,
    view: str,
    sample_name: str,
    tag: str = DEFAULT_TAG,
    namespace_access_list: List[str] = Depends(get_namespace_access_list),
    agent: PEPDatabaseAgent = Depends(get_db),
):
    if namespace not in namespace_access_list:
        raise HTTPException(
            detail="You do not have permission to delete sample from this view.",
            status_code=401,
        )
    try:
        agent.view.remove_sample(
            namespace=namespace,
            name=project,
            tag=tag,
            view_name=view,
            sample_name=sample_name,
        )
    except SampleNotInViewError:
        raise HTTPException(
            status_code=404,
            detail=f"Sample '{sample_name}' not found in view '{view}'",
        )
    except ViewNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"View '{view}' not found in project '{namespace}/{project}:{tag}'",
        )
    return JSONResponse(
        content={
            "message": "Sample deleted from view successfully.",
            "registry": f"{namespace}/{project}:{tag}",
        },
        status_code=202,
    )


@project.delete(
    "/views/{view}",
    summary="Delete a view",
    tags=["views"],
)
def delete_view(
    namespace: str,
    project: str,
    view: str,
    tag: str = DEFAULT_TAG,
    namespace_access_list: List[str] = Depends(get_namespace_access_list),
    agent: PEPDatabaseAgent = Depends(get_db),
):
    if namespace not in namespace_access_list:
        raise HTTPException(
            detail="You do not have permission to delete this view.",
            status_code=401,
        )
    try:
        agent.view.delete(
            project_namespace=namespace,
            project_name=project,
            project_tag=tag,
            view_name=view,
        )
    except ViewNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"View '{view}' not found in project '{namespace}/{project}:{tag}'",
        )
    except Exception as exc:
        server_error(exc, "delete_view")
        raise HTTPException(
            status_code=400,
            detail="Could not delete view. Server error!",
        )
    return JSONResponse(
        content={
            "message": "View deleted successfully.",
            "registry": f"{namespace}/{project}:{tag}",
        },
        status_code=202,
    )


@project.get(
    "/history",
    summary="Get project history",
    response_model=HistoryAnnotationModel,
)
def get_project_history(
    namespace: str,
    project: str,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Get full project history
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="History not found for this project",
            status_code=404,
        )
    return agent.project.get_history(namespace, project, tag=tag)


@project.get(
    "/history/{history_id}",
    summary="Get project history by id",
    response_model=ProjectHistoryResponse,
)
def get_project_history_by_id(
    namespace: str,
    project: str,
    history_id: int,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Get a project dict from history by id
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="History not found",
            status_code=404,
        )
    try:
        project_at_history = agent.project.get_project_from_history(
            namespace,
            project,
            tag=tag,
            history_id=history_id,
            raw=True,
            with_id=True,
        )
        # convert the config to a yaml string
        project_at_history["config"] = yaml.dump(project_at_history["config"])
        return project_at_history

    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{namespace}/{project}:{tag}' not found",
        )
    except HistoryNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"History '{history_id}' not found in project '{namespace}/{project}:{tag}'",
        )
    except HistoryBrokenError:
        # Some versions saved before pepdbagent 0.13.2 did not record enough to
        # be rebuilt. Opening one used to give a project with samples quietly
        # missing, and restoring it deleted the rest, so pepdbagent now refuses.
        raise HTTPException(
            status_code=422,
            detail=(
                f"Version '{history_id}' of '{namespace}/{project}:{tag}' cannot "
                "be opened. It was saved before a bug in how PEPhub recorded "
                "history was fixed, and too little was stored to rebuild it. "
                "The current version of the project is unaffected, and newer "
                "versions can still be opened and restored."
            ),
        )


@project.delete(
    "/history/{history_id}",
    summary="delete project history by id",
    response_model=ProjectHistoryResponse,
)
def delete_project_history_by_id(
    namespace: str,
    project: str,
    history_id: int,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Delete a project from history by id
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="History not found for this project",
            status_code=404,
        )
    try:
        agent.project.delete_history(namespace, project, tag=tag, history_id=history_id)
        return JSONResponse(
            content={
                "message": "History deleted.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )

    except Exception as _e:
        server_error(_e, "delete_project_history_by_id")
        raise HTTPException(
            status_code=400,
            detail="Could not delete history. Server error.",
        )


@project.post(
    "/history/{history_id}/restore",
    summary="Restore project history by id",
)
def restore_project_history_by_id(
    namespace: str,
    project: str,
    history_id: int,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
    user_name: Optional[str] = Depends(get_user_from_session_info),
):
    """
    Restore a project from history by id
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="History not found for this project",
            status_code=404,
        )
    try:
        agent.project.restore(
            namespace,
            project,
            tag=tag,
            history_id=history_id,
            user=user_name,
        )
        return JSONResponse(
            content={
                "message": "Project restored.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )

    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{namespace}/{project}:{tag}' not found",
        )
    except HistoryNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"History '{history_id}' not found in project '{namespace}/{project}:{tag}'",
        )
    except HistoryBrokenError:
        # Some versions saved before pepdbagent 0.13.2 did not record enough to
        # be rebuilt. Opening one used to give a project with samples quietly
        # missing, and restoring it deleted the rest, so pepdbagent now refuses.
        raise HTTPException(
            status_code=422,
            detail=(
                f"Version '{history_id}' of '{namespace}/{project}:{tag}' cannot "
                "be opened. It was saved before a bug in how PEPhub recorded "
                "history was fixed, and too little was stored to rebuild it. "
                "The current version of the project is unaffected, and newer "
                "versions can still be opened and restored."
            ),
        )


@project.get(
    "/history/{history_id}/zip",
    summary="Zip a project history by id",
    response_class=FileResponse,
)
def get_zip_snapshot(
    namespace: str,
    project: str,
    history_id: int,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Get a project dict from history by id
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="History not found",
            status_code=404,
        )
    try:
        return zip_pep(
            agent.project.get_project_from_history(
                namespace,
                project,
                tag=tag,
                history_id=history_id,
                raw=True,
            )
        )

    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{namespace}/{project}:{tag}' not found",
        )
    except HistoryNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"History '{history_id}' not found in project '{namespace}/{project}:{tag}'",
        )
    except HistoryBrokenError:
        # Some versions saved before pepdbagent 0.13.2 did not record enough to
        # be rebuilt. Opening one used to give a project with samples quietly
        # missing, and restoring it deleted the rest, so pepdbagent now refuses.
        raise HTTPException(
            status_code=422,
            detail=(
                f"Version '{history_id}' of '{namespace}/{project}:{tag}' cannot "
                "be opened. It was saved before a bug in how PEPhub recorded "
                "history was fixed, and too little was stored to rebuild it. "
                "The current version of the project is unaffected, and newer "
                "versions can still be opened and restored."
            ),
        )


@project.delete(
    "/history",
    summary="Delete all project history",
)
def delete_full_history(
    namespace: str,
    project: str,
    tag: str = DEFAULT_TAG,
    agent: PEPDatabaseAgent = Depends(get_db),
    list_of_admins: Optional[list] = Depends(get_namespace_access_list),
):
    """
    Delete all project history
    """
    if namespace not in (list_of_admins or []):
        raise HTTPException(
            detail="History not found for this project",
            status_code=404,
        )
    try:
        agent.project.delete_history(namespace, project, tag=tag)
        return JSONResponse(
            content={
                "message": "History deleted.",
                "registry": f"{namespace}/{project}:{tag}",
            },
            status_code=202,
        )

    except Exception as _e:
        server_error(_e, "delete_full_history")
        raise HTTPException(
            status_code=400,
            detail="Could not delete history. Server error.",
        )


# @project.post(
#     "/standardize",
#     summary="Standardize PEP metadata column headers",
#     response_model=StandardizerResponse,
# )
# async def get_standardized_cols(
#     pep: dict = Depends(get_project),
#     schema: str = "",
# ):
#     """
#     Standardize PEP metadata column headers using BEDms.

#     :param pep: PEP string to be standardized
#     :param schema: Schema for AttrStandardizer

#     :return dict: Standardized results
#     """

#     if schema == "" or schema not in ["ENCODE", "BEDBASE", "FAIRTRACKS"]:
#         raise HTTPException(
#             status_code=404,
#             detail="Schema not available! Available schemas are ENCODE, BEDBASE and FAIRTRACKS.",
#         )

#     if len(pep["_sample_dict"]) > MAX_STANDARDIZED_PROJECT_SIZE:
#         # raise HTTPException(
#         #     status_code=400,
#         #     detail=f"Project is too large. Cannot standardize. "
#         #            f"Limit is {MAX_STANDARDIZED_PROJECT_SIZE} samples.",
#         # )
#         prj = peppy.Project.from_dict(
#             {
#                 "_config": pep["_config"],
#                 "_sample_dict": pep["_sample_dict"][:50],
#             }
#         )
#     else:
#         prj = peppy.Project.from_dict(pep)
#     model = AttrStandardizer(repo_id=BEDMS_REPO_URL, model_name=schema.lower())

#     try:
#         results = model.standardize(pep=prj)
#     except Exception as e:
#         _LOGGER.error(f"Error standardizing PEP. {e}")
#         raise HTTPException(
#             status_code=400,
#             detail=f"Error standardizing PEP.",
#         )

#     return StandardizerResponse(results=results)
