"""
Search service - Business logic for search operations using mock data.
"""

from typing import List, Tuple
import logging
logger = logging.getLogger(__name__)
from cachetools import TTLCache
from ..code.rust_delegated_search import search as protein_search
from ..code.constants import show_info
from datetime import datetime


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

        Returns:
            Tuple of (results_list, total_count)
        """
        start_time = datetime.now()
        # Create cache key from search parameters
        cache_key = self._create_cache_key(
            query, min_len, max_len, search_limit, species, do_ranked_search)

        # Check if results are in cache
        if cache_key in self._cache:
            logger.info(f"[CACHE HIT] Serving results from cache for query: {query}")
            all_results = self._cache[cache_key]
        else:
            logger.info(f"[CACHE MISS] Executing search for query: {query}")
            # Execute search query
            all_results = await self._execute_search(query, min_len, max_len, search_limit, species, do_ranked_search)
            # Store in cache
            self._cache[cache_key] = all_results
            logger.info(
                f"[CACHE SET] Cached results for query: {query} (TTL: 5 minutes)")

        # Get total count
        total = len(all_results)
        elapsed_time = datetime.now() - start_time
        logger.info(f"Search completed in {str(elapsed_time).split('.')[0]} (HH:MM:SS) with {total} results.")
        return all_results, total, elapsed_time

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
            results = protein_search(query, min_len, max_len, species, search_limit, do_ranked_search)
            show_info(results, limit=10)
            return results
        
        except Exception as e:
            logger.exception(f"Protein search failed for query '{query}'")
            raise
