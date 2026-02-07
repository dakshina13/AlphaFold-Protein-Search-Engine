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
    limit: int = Field(10, ge=1, le=100, description="Number of results to return")
    offset: int = Field(0, ge=0, description="Pagination offset")
    filters: Optional[Dict[str, Any]] = Field(None, description="Optional search filters")
    
    class Config:
        json_schema_extra = {
            "example": {
                "q": "machine learning",
                "limit": 10,
                "offset": 0,
                "filters": {"category": "technology"}
            }
        }


class SearchResultItem(BaseModel):
    """
    Model for individual search result item.
    """
    id: str = Field(..., description="Unique identifier for the result")
    title: str = Field(..., description="Result title")
    description: str = Field(..., description="Result description or snippet")
    url: str = Field(..., description="URL to the result")
    score: Optional[float] = Field(None, description="Relevance score (0-1)")
    metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata")
    
    class Config:
        json_schema_extra = {
            "example": {
                "id": "123",
                "title": "Introduction to Machine Learning",
                "description": "A comprehensive guide to machine learning fundamentals...",
                "url": "https://example.com/ml-guide",
                "score": 0.95,
                "metadata": {
                    "author": "John Doe",
                    "published_date": "2024-01-15"
                }
            }
        }


class SearchResponse(BaseModel):
    """
    Model for search API response with pagination.
    """
    query: str = Field(..., description="Original search query")
    total: int = Field(..., description="Total number of results matching the query")
    results: List[SearchResultItem] = Field(..., description="List of search results")
    page: int = Field(..., description="Current page number")
    limit: int = Field(..., description="Results per page")
    
    class Config:
        json_schema_extra = {
            "example": {
                "query": "machine learning",
                "total": 42,
                "results": [
                    {
                        "id": "123",
                        "title": "Introduction to Machine Learning",
                        "description": "A comprehensive guide...",
                        "url": "https://example.com/ml-guide",
                        "score": 0.95,
                        "metadata": {}
                    }
                ],
                "page": 1,
                "limit": 10
            }
        }


class SearchSuggestion(BaseModel):
    """
    Model for search autocomplete suggestions.
    """
    text: str = Field(..., description="Suggested search term")
    score: Optional[float] = Field(None, description="Suggestion relevance score")
    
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
    suggestions: List[SearchSuggestion] = Field(..., description="List of suggestions")
    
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
