"""
Search API routes and endpoints.
"""

from fastapi import APIRouter, Query, HTTPException, status
from app.models.search import SearchResponse, SuggestionsResponse
from app.services.search_service import SearchService
from app.utils.preprocessing import preprocess_query
from typing import Optional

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
    filters: Optional[str] = Query(
        None,
        description="Optional JSON string for filters (e.g., '{\"category\": \"programming\"}')"
    )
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
        service = get_search_service()
        
        # Preprocess the query
        processed_query = preprocess_query(q)
        
        # Parse filters if provided
        parsed_filters = None
        if filters:
            import json
            try:
                parsed_filters = json.loads(filters)
            except json.JSONDecodeError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid filters JSON format"
                )
        
        # Execute search
        results, total = await service.search(processed_query, limit, offset, parsed_filters)
        
        return SearchResponse(
            query=q,  # Return original query to user
            total=total,
            results=results,
            page=offset // limit + 1,
            limit=limit
        )
        
    except HTTPException:
        raise
    except Exception as e:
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
