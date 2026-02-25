"""
Search service - Business logic for search operations using mock data.
"""

import json
import os
from typing import List, Tuple, Optional, Dict, Any
from app.models.search import SearchSuggestion
from ..code.main import search as protein_search
from ..code.constants import MAX_PROTEINS
from ..code.filtering import get_protein_names_from_ids, show_results
from datetime import datetime

class SearchService:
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
        # Execute search query
        all_results = await self._execute_search(query, min_len, max_len, search_limit, species, do_ranked_search)
        
        # Get total count
        total = len(all_results)
        
        # Apply pagination
        paginated_results = all_results[offset:offset + limit]
        
        return paginated_results, total
    
    async def _execute_search(
        self, 
        query: str,
        min_len: int,
        max_len: int,
        search_limit: int,
        species: str,
        do_ranked_search: bool
    ) -> List[str]:
        print(f"Executing %s %s search for \"{query}\" with filter \"{species}\", with len = [{min_len}, {max_len}]:"%("unlimited" if search_limit >= MAX_PROTEINS else f"{search_limit}-limited", "ranked" if do_ranked_search else "unranked"))
        
        preliminary_results = protein_search(query, min_len, max_len, species, search_limit, do_ranked_search)
        results = get_protein_names_from_ids(preliminary_results)

        show_results(results)
        return results

        