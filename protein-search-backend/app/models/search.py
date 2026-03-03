"""
Pydantic models for search-related requests and responses.
"""

from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any


class SearchQuery(BaseModel):
    """
    Model for search query parameters.
    """
    q: str = Field(..., min_length=1, description="Search query string")
    limit: int = Field(
        10, ge=1, le=100, description="Number of results to return")
    offset: int = Field(0, ge=0, description="Pagination offset")
    min_len: Optional[int] = Field(
        0, ge=0, le=50000, description="Minimum aa chain length")
    max_len: Optional[int] = Field(
        50000, ge=0, le=50000, description="Maximum aa chain length")
    search_limit: Optional[int] = Field(
        1000000000, ge=0, le=1000000000, description="Search is interrupted when limit is reached")
    species: Optional[str] = Field("", description="TaxID or species name")
    do_ranked_search: Optional[bool] = Field(
        True, description="Rank results according to TF-IDF")


class SearchResponse(BaseModel):
    """
    Model for search API response with pagination.
    """
    query: str = Field(..., description="Original search query")
    total: int = Field(...,
                       description="Total number of results matching the query")
    results: List[Dict[str, Any]] = Field(..., description="List of search results")
    page: int = Field(..., description="Current page number")
    limit: int = Field(..., description="Results per page")
    min_len: Optional[int] = Field(
        0, ge=0, le=50000, description="Minimum aa chain length")
    max_len: Optional[int] = Field(
        50000, ge=0, le=50000, description="Maximum aa chain length")
    search_limit: Optional[int] = Field(
        1000000000, ge=0, le=1000000000, description="Search is interrupted when limit is reached")
    species: Optional[str] = Field("", description="TaxID or species name")
    do_ranked_search: Optional[bool] = Field(
        True, description="Rank results according to TF-IDF")
    search_time: str = Field(..., description="Time taken to run the search")


class SearchSuggestion(BaseModel):
    """
    Model for search autocomplete suggestions.
    """
    text: str = Field(..., description="Suggested search term")
    score: Optional[float] = Field(
        None, description="Suggestion relevance score")

    class Config:
        json_schema_extra = {
            "example": {
                "text": "machine learning algorithms",
                "score": 0.87
            }
        }


class SuggestionsResponse(BaseModel):
    """
    Model for suggestions API response.
    """
    query: str = Field(..., description="Partial query used for suggestions")
    suggestions: List[SearchSuggestion] = Field(
        ..., description="List of suggestions")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "mach",
                "suggestions": [
                    {"text": "machine learning", "score": 0.95},
                    {"text": "machine learning algorithms", "score": 0.87}
                ]
            }
        }
