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
        filters: Optional[Dict[str, Any]] = None
    ) -> Tuple[List[SearchResultItem], int]:
        # Execute search query
        all_results = await self._execute_search(query, filters)
        
        # Get total count
        total = len(all_results)
        
        # Apply pagination
        paginated_results = all_results[offset:offset + limit]
        
        return paginated_results, total
    
    async def _execute_search(
        self, 
        query: str, 
        filters: Optional[Dict[str, Any]]
    ) -> List[SearchResultItem]:
        preliminary_results: list = protein_search(query, min_len, max_len, species, search_limit, do_ranked_search)
        results = get_protein_names_from_ids(preliminary_results)
        show_results(results)
        return results
