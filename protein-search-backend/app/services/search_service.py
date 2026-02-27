"""
Search service - Business logic for search operations using mock data.
"""

from typing import List, Tuple
from cachetools import TTLCache
from ..code.rust_delegated_search import search as protein_search
from ..code.constants import MAX_PROTEINS, show_results
from ..code.maps import get_protein_names_from_ids

class SearchService:
    def __init__(self):
        # TTL cache with 5 minutes (300 seconds) expiration
        # maxsize=100 means it can store up to 100 different search queries
        self._cache = TTLCache(maxsize=100, ttl=300)
    
    def _create_cache_key(
        self,
        query: str,
        min_len: int,
        max_len: int,
        search_limit: int,
        species: str,
        do_ranked_search: bool
    ) -> str:
        """Create a unique cache key from search parameters."""
        return f"{query}|{min_len}|{max_len}|{search_limit}|{species}|{do_ranked_search}"
    
    async def search(
        self, 
        query: str, 
        limit: int = 10, 
        offset: int = 0,
        min_len: int = 0,
        max_len: int = 50000,
        search_limit: int = 1000000000,
        species: str = "",
        do_ranked_search: bool = True
    ) -> Tuple[List[str], int]:
        """
        Perform search and return results with total count.
        
        Note: The query parameter should already be preprocessed by the 
        preprocessing utility before being passed to this method.
        
        Args:
            query: Preprocessed search query string (lowercase, cleaned)
            limit: Maximum number of results to return
            offset: Number of results to skip (for pagination)
            filters: Optional dictionary of filter criteria (e.g., {"category": "programming"})
        
        Returns:
            Tuple of (results_list, total_count)
        """
        # Create cache key from search parameters
        cache_key = self._create_cache_key(query, min_len, max_len, search_limit, species, do_ranked_search)
        
        # Check if results are in cache
        if cache_key in self._cache:
            print(f"[CACHE HIT] Serving results from cache for query: {query}")
            all_results = self._cache[cache_key]
        else:
            print(f"[CACHE MISS] Executing search for query: {query}")
            # Execute search query
            all_results = await self._execute_search(query, min_len, max_len, search_limit, species, do_ranked_search)
            # Store in cache
            self._cache[cache_key] = all_results
            print(f"[CACHE SET] Cached results for query: {query} (TTL: 5 minutes)")
        
        # Get total count
        total = len(all_results)
        
        # Apply pagination
        paginated_results = all_results[offset:offset + limit]
        
        return paginated_results, total
    
    async def _execute_search(
        self, 
        query: str,
        min_len: int = 0,
        max_len: int = 50000,
        search_limit: int = 1000000000,
        species: str = "",
        do_ranked_search: bool = True
    ) -> List[str]:
        try:
            preliminary_results = protein_search(query, min_len, max_len, species, search_limit, do_ranked_search)
            results = get_protein_names_from_ids(preliminary_results)
            show_results(results)
            return results
        except Exception as e:
            print(f"Error during protein search: {e}")
            return []