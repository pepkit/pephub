import logging
from typing import List, Optional

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pepdbagent import PEPDatabaseAgent
from pepdbagent.models import Namespace, NamespaceList
from qdrant_client import QdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    Fusion,
    FusionQuery,
    MatchValue,
    Prefetch,
    ScoredPoint,
    SearchParams,
)

from ....const import (
    DEFAULT_QDRANT_COLLECTION_NAME,
    MAX_LIST_LIMIT,
    MAX_SEARCH_QUERY_LENGTH,
)
from ....dependencies import (
    get_db,
    get_encoder,
    get_namespace_access_list,
    get_qdrant,
)
from ....embedding import Encoder, EncoderError, EncoderInputError
from ....telltale_app import dead_end
from ...models import SearchQuery, SearchReturnModel

load_dotenv()

_LOGGER = logging.getLogger(__name__)

search = APIRouter(prefix="/api/v1/search", tags=["search"])


@search.get(
    "/namespaces", summary="Search for namespaces", response_model=NamespaceList
)
def search_for_namespaces(
    limit: int = Query(MAX_LIST_LIMIT, ge=0, le=MAX_LIST_LIMIT),
    query: Optional[str] = Query("", max_length=MAX_SEARCH_QUERY_LENGTH),
    offset: int = Query(0, ge=0),
    agent: PEPDatabaseAgent = Depends(get_db),
) -> NamespaceList:
    return agent.namespace.get(limit=limit, query=query or "", offset=offset)


# perform a search
@search.post("/", summary="Search for a PEP", response_model=SearchReturnModel)
def search_for_pep(
    query: SearchQuery,
    qdrant: QdrantClient = Depends(get_qdrant),
    encoder: Optional[Encoder] = Depends(get_encoder),
    agent: PEPDatabaseAgent = Depends(get_db),
    namespace_access: List[str] = Depends(get_namespace_access_list),
) -> SearchReturnModel:
    """
    Perform a search for PEPs. This can be done using qdrant (semantic search),
    or with basic SQL string matches.
    """
    limit = query.limit
    offset = query.offset

    # get namespaces:
    namespaces: list[Namespace] = agent.namespace.get(
        query=query.query, admin=namespace_access, limit=limit, offset=offset
    ).results

    if qdrant is not None:
        try:
            dense_query = encoder.embed_dense(query.query)
            sparse_embeddings = encoder.embed_sparse(query.query)
        except EncoderInputError as e:
            _LOGGER.info(f"Search query rejected: {e}")
            return JSONResponse(
                status_code=400,
                content={"detail": "The search query could not be embedded"},
            )
        except EncoderError as e:
            # the error names internal servers, so it goes to the log, not the reply
            _LOGGER.error(f"Search embedding failed: {e}")
            dead_end("search_unavailable", detail={"query_len": len(query.query)})
            return JSONResponse(
                status_code=503,
                content={"detail": "Semantic search is temporarily unavailable"},
            )

        must_statement = [
            FieldCondition(
                key="name",
                match=MatchValue(value=query.query),
            )
        ]

        if sparse_embeddings:
            hybrid_query = [
                # Dense retrieval: semantic understanding
                Prefetch(query=dense_query, using="dense", limit=limit + offset),
                # Sparse retrieval: exact technical term matching
                Prefetch(query=sparse_embeddings, using="sparse", limit=limit + offset),
                # Exact match retrieval: precise filtering
                Prefetch(filter=Filter(must=must_statement), limit=10),
            ]
        else:
            hybrid_query = [
                # Dense retrieval: semantic understanding
                Prefetch(query=dense_query, using="dense", limit=limit + offset),
                # Exact match retrieval: precise filtering
                Prefetch(filter=Filter(must=must_statement), limit=10),
            ]

        vector_results = qdrant.query_points(
            collection_name=DEFAULT_QDRANT_COLLECTION_NAME,
            limit=limit,
            offset=offset,
            prefetch=hybrid_query,
            query=FusionQuery(fusion=Fusion.RRF),
            with_payload=True,
            with_vectors=False,
            search_params=SearchParams(
                exact=True,
            ),
            # query_filter=(
            #     models.Filter(must=should_statement) if should_statement else None
            # ),
        ).points

        if not vector_results and not namespaces:
            dead_end(
                "search_empty",
                detail={"query_len": len(query.query), "result_count": 0},
            )

        return SearchReturnModel(
            query=query.query,
            results=vector_results,
            namespace_hits=namespaces,
            limit=limit,
            offset=offset,
            total=len(vector_results),
        )

    else:
        # fallback to SQL search
        results = agent.annotation.get(query=query.query, limit=limit, offset=offset)

        # emulate qdrant response from the SQL search
        # for frontend compatibility
        parsed_results = [
            ScoredPoint(
                id=f"{r.namespace}/{r.name}:{r.tag}",
                version=0,
                score=1.0,  # SQL search, so we just set the score to 1.0
                payload={
                    "description": r.description,
                    "registry": f"{r.namespace}/{r.name}:{r.tag}",
                },
                vector=None,
            )
            for r in results.results
        ]

        if not parsed_results and not namespaces:
            dead_end(
                "search_empty",
                detail={"query_len": len(query.query), "result_count": 0},
            )

        return SearchReturnModel(
            query=query.query,
            results=parsed_results,
            namespace_hits=namespaces,
            limit=limit,
            offset=offset,
            total=results.count,
        )
