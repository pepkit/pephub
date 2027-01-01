from dotenv import load_dotenv
from fastapi import APIRouter

from ...._version import __version__
from ....const import ALL_VERSIONS
from ...models import (
    BaseEndpointResponseModel,
    Organization,
    ServiceInfo,
    ServiceType,
    VersionResponseModel,
)

load_dotenv()

api = APIRouter(prefix="/api/v1", tags=["base"])


@api.get("/", response_model=BaseEndpointResponseModel)
async def api_base():
    """
    Base API endpoint.
    """
    return {
        **ALL_VERSIONS,
        "message": "Welcome to the PEPHub API.",
    }


@api.get("/_version", response_model=VersionResponseModel)
async def version():
    return dict(**ALL_VERSIONS)


@api.get("/service-info", response_model=ServiceInfo)
async def service_info():
    """What this server is, as GA4GH service-info."""
    return ServiceInfo(
        id="org.databio.pephub",
        name="PEPhub",
        type=ServiceType(group="org.databio", artifact="pephub", version="1.0.0"),
        organization=Organization(name="Databio Lab", url="https://databio.org"),
        version=__version__,
    )
