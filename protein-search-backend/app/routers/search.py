"""
Search API routes and endpoints.
"""

from fastapi import APIRouter, Query, HTTPException, status
from app.models.search import SearchResponse, SuggestionsResponse
from app.services.search_service import SearchService
from app.utils.preprocessing import preprocess_query
from typing import Optional
import logging
logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/search",
    tags=["search"],
    responses={
        404: {"description": "Not found"},
        500: {"description": "Internal server error"}
    }
)

# Create a single instance of SearchService
_search_service = None


def get_search_service() -> SearchService:
    """
    Get the SearchService singleton instance.
    """
    global _search_service
    if _search_service is None:
        _search_service = SearchService()
    return _search_service


@router.get("", response_model=SearchResponse, summary="Search for results")
async def search(
    q: str = Query(
        ...,
        min_length=1,
        description="Search query string",
        example="machine learning"
    ),
    limit: int = Query(
        10,
        ge=1,
        le=100,
        description="Number of results to return"
    ),
    offset: int = Query(
        0,
        ge=0,
        description="Pagination offset"
    ),
    min_len: Optional[int] = Query(
        0, ge=0, le=50000, description="Minimum aa chain length"),
    max_len: Optional[int] = Query(
        50000, ge=0, le=50000, description="Maximum aa chain length"),
    search_limit: Optional[int] = Query(
        1000000000, ge=0, le=1000000000, description="Search is interrupted when limit is reached"),
    species: Optional[str] = Query("", description="TaxID or species name"),
    do_ranked_search: Optional[bool] = Query(
        True, description="Rank results according to TF-IDF")

):
    """
    Search endpoint that returns paginated results.

    **Parameters:**
    - **q**: Search query string (required)
    - **limit**: Maximum number of results (1-100, default: 10)
    - **offset**: Number of results to skip for pagination (default: 0)
    - **filters**: Optional JSON string containing filter criteria

    **Returns:**
    - Paginated search results with metadata

    **Example:**
    ```
    GET /api/v1/search?q=fastapi&limit=20&offset=0
    GET /api/v1/search?q=python&filters={"category":"programming"}
    ```
    """
    try:
        logger.info(f"Received search request for Query : {q}")
        service = get_search_service()

        # Execute search
        results, total, elapsed_time = await service.search(q, min_len, max_len, search_limit, species, do_ranked_search)

        logger.info(f"Search completed: {total} results in {elapsed_time}")
        return SearchResponse(
            query=q,  # Return original query to user
            total=total,
            results=results,
            page=offset // limit + 1,
            limit=limit,
            min_len=min_len,
            max_len=max_len,
            search_limit=search_limit,
            species=species,
            do_ranked_search=do_ranked_search,
            search_time=str(elapsed_time)
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Search failed for query '{q}'")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Search failed: {str(e)}"
        )


@router.get(
    "/suggestions",
    response_model=SuggestionsResponse,
    summary="Get search suggestions"
)
async def get_suggestions(
    q: str = Query(
        ...,
        min_length=1,
        description="Partial search query for autocomplete",
        example="mach"
    ),
    limit: int = Query(
        5,
        ge=1,
        le=10,
        description="Number of suggestions to return"
    )
):
    """
    Get autocomplete suggestions based on partial query.

    **Parameters:**
    - **q**: Partial search query (required)
    - **limit**: Maximum number of suggestions (1-10, default: 5)

    **Returns:**
    - List of suggested search terms

    **Example:**
    ```
    GET /api/v1/search/suggestions?q=fast&limit=5
    ```
    """
    try:
        service = get_search_service()

        # Preprocess the query
        processed_query = preprocess_query(q)

        # Get suggestions
        suggestions = await service.get_suggestions(processed_query, limit)

        return SuggestionsResponse(
            query=q,  # Return original query to user
            suggestions=suggestions
        )

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get suggestions: {str(e)}"
        )
