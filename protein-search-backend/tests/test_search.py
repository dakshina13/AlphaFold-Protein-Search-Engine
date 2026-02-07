"""
Test cases for search API endpoints.
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


class TestHealthEndpoint:
    """Test health check endpoint."""
    
    def test_health_check(self):
        """Test that health endpoint returns 200 and correct status."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "service" in data
        assert "version" in data


class TestRootEndpoint:
    """Test root endpoint."""
    
    def test_root_endpoint(self):
        """Test that root endpoint returns API information."""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert "message" in data
        assert "version" in data
        assert "docs" in data


class TestSearchEndpoint:
    """Test search endpoint."""
    
    def test_search_basic_query(self):
        """Test basic search with query parameter."""
        response = client.get("/api/v1/search?q=test")
        assert response.status_code == 200
        data = response.json()
        assert "query" in data
        assert "results" in data
        assert "total" in data
        assert "page" in data
        assert "limit" in data
        assert data["query"] == "test"
    
    def test_search_with_pagination(self):
        """Test search with limit and offset."""
        response = client.get("/api/v1/search?q=test&limit=5&offset=10")
        assert response.status_code == 200
        data = response.json()
        assert data["limit"] == 5
        assert data["page"] == 3  # offset 10 / limit 5 + 1 = page 3
    
    def test_search_missing_query(self):
        """Test search without query parameter should fail."""
        response = client.get("/api/v1/search")
        assert response.status_code == 422  # Validation error
    
    def test_search_empty_query(self):
        """Test search with empty query should fail."""
        response = client.get("/api/v1/search?q=")
        assert response.status_code == 422  # Validation error
    
    def test_search_limit_validation(self):
        """Test that limit is validated correctly."""
        # Test limit too high
        response = client.get("/api/v1/search?q=test&limit=200")
        assert response.status_code == 422
        
        # Test limit too low
        response = client.get("/api/v1/search?q=test&limit=0")
        assert response.status_code == 422
        
        # Test valid limit
        response = client.get("/api/v1/search?q=test&limit=50")
        assert response.status_code == 200
    
    def test_search_offset_validation(self):
        """Test that offset is validated correctly."""
        # Test negative offset
        response = client.get("/api/v1/search?q=test&offset=-1")
        assert response.status_code == 422
        
        # Test valid offset
        response = client.get("/api/v1/search?q=test&offset=20")
        assert response.status_code == 200
    
    def test_search_with_filters(self):
        """Test search with JSON filters."""
        filters = '{"category": "programming"}'
        response = client.get(f"/api/v1/search?q=test&filters={filters}")
        assert response.status_code == 200
    
    def test_search_invalid_filters(self):
        """Test search with invalid JSON filters."""
        filters = 'invalid-json'
        response = client.get(f"/api/v1/search?q=test&filters={filters}")
        assert response.status_code == 400
    
    def test_search_preprocessing(self):
        """Test that query preprocessing works correctly."""
        # Query with extra spaces should be handled
        response = client.get("/api/v1/search?q=  python   programming  ")
        assert response.status_code == 200
        
        # Query with special characters should be sanitized
        response = client.get("/api/v1/search?q=test';--")
        assert response.status_code == 200
    
    def test_search_case_insensitive(self):
        """Test that search is case-insensitive."""
        response1 = client.get("/api/v1/search?q=PYTHON")
        response2 = client.get("/api/v1/search?q=python")
        
        assert response1.status_code == 200
        assert response2.status_code == 200
        # Both should return results
        data1 = response1.json()
        data2 = response2.json()
        assert data1["total"] == data2["total"]
    
    def test_search_real_data(self):
        """Test search with actual mock data."""
        response = client.get("/api/v1/search?q=python")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] > 0  # Should find Python-related documents
        assert len(data["results"]) > 0


class TestSuggestionsEndpoint:
    """Test suggestions/autocomplete endpoint."""
    
    def test_suggestions_basic(self):
        """Test basic suggestions request."""
        response = client.get("/api/v1/search/suggestions?q=test")
        assert response.status_code == 200
        data = response.json()
        assert "query" in data
        assert "suggestions" in data
        assert data["query"] == "test"
        assert isinstance(data["suggestions"], list)
    
    def test_suggestions_with_limit(self):
        """Test suggestions with custom limit."""
        response = client.get("/api/v1/search/suggestions?q=test&limit=3")
        assert response.status_code == 200
        data = response.json()
        assert len(data["suggestions"]) <= 3
    
    def test_suggestions_missing_query(self):
        """Test suggestions without query should fail."""
        response = client.get("/api/v1/search/suggestions")
        assert response.status_code == 422
    
    def test_suggestions_limit_validation(self):
        """Test that suggestions limit is validated."""
        # Test limit too high
        response = client.get("/api/v1/search/suggestions?q=test&limit=20")
        assert response.status_code == 422
        
        # Test valid limit
        response = client.get("/api/v1/search/suggestions?q=test&limit=5")
        assert response.status_code == 200
    
    def test_suggestions_preprocessing(self):
        """Test that query preprocessing works for suggestions."""
        # Query with extra spaces
        response = client.get("/api/v1/search/suggestions?q=  pyth  ")
        assert response.status_code == 200
        
        # Query with special characters
        response = client.get("/api/v1/search/suggestions?q=test';")
        assert response.status_code == 200
    
    def test_suggestions_real_data(self):
        """Test suggestions with actual mock data."""
        response = client.get("/api/v1/search/suggestions?q=pyth")
        assert response.status_code == 200
        data = response.json()
        # Should return suggestions containing 'pyth'
        assert isinstance(data["suggestions"], list)


class TestSearchIntegration:
    """Integration tests for search functionality."""
    
    def test_search_result_structure(self):
        """Test that search results have correct structure."""
        response = client.get("/api/v1/search?q=python")
        assert response.status_code == 200
        data = response.json()
        
        if len(data["results"]) > 0:
            result = data["results"][0]
            assert "id" in result
            assert "title" in result
            assert "description" in result
            assert "url" in result
            assert "score" in result
            assert "metadata" in result
    
    def test_pagination_consistency(self):
        """Test that pagination works consistently."""
        # Get first page
        response1 = client.get("/api/v1/search?q=python&limit=5&offset=0")
        assert response1.status_code == 200
        
        # Get second page
        response2 = client.get("/api/v1/search?q=python&limit=5&offset=5")
        assert response2.status_code == 200
        
        # Both should have same query and total
        data1 = response1.json()
        data2 = response2.json()
        assert data1["query"] == data2["query"]
        assert data1["total"] == data2["total"]
        assert data1["page"] == 1
        assert data2["page"] == 2
    
    def test_relevance_scoring(self):
        """Test that results are sorted by relevance score."""
        response = client.get("/api/v1/search?q=python")
        assert response.status_code == 200
        data = response.json()
        
        if len(data["results"]) > 1:
            scores = [r["score"] for r in data["results"]]
            # Scores should be in descending order
            assert scores == sorted(scores, reverse=True)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
