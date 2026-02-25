"""
Search service - Business logic for search operations using mock data.
"""

import json
import os
from typing import List, Tuple, Optional, Dict, Any
from app.models.search import SearchSuggestion
from ..code.main import search as protein_search, rank as protein_rank
from ..code.constants import MAX_PROTEINS
from ..code.filtering import get_protein_names_from_ids, show_results
from datetime import datetime

class SearchService:
    """
    Service class handling search business logic with in-memory mock data.
    """
    
    def __init__(self):
        """
        Initialize search service and load mock documents.
        """
        self.documents = self._load_documents()
    
    def _load_documents(self) -> List[Dict[str, Any]]:
        """
        Load mock documents from JSON file.
        
        Returns:
            List of document dictionaries
        """
        try:
            # Get the path to documents.json
            current_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            data_path = os.path.join(current_dir, 'data', 'documents.json')
            
            with open(data_path, 'r', encoding='utf-8') as f:
                documents = json.load(f)
            
            print(f"✅ Loaded {len(documents)} documents from mock data")
            print("Testing basic search...")

            query = "aaa"
            min_len = 0
            max_len = 50000
            species_filter = ""
            search_limit = MAX_PROTEINS
            do_ranked_search = True
            print(f"Executing %s %s search for \"{query}\" with filter \"{species_filter}\", with len = [{min_len}, {max_len}]:"%("unlimited" if search_limit >= MAX_PROTEINS else f"{search_limit}-limited", "ranked" if do_ranked_search else "unranked"))
            start_time = datetime.now()
            preliminary_results = protein_search(query, min_len, max_len, species_filter, search_limit)
            print(f"Preliminary results extracted in " + str(datetime.now() - start_time))
            show_results(preliminary_results)
            results = get_protein_names_from_ids(preliminary_results)
            show_results(results)

            return documents
            
        except Exception as e:
            print(f"⚠️  Failed to load documents: {e}")
            return []
    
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
        """
        Execute the search query against mock documents.
        
        Performs full-text search across title, description, and tags.
        Calculates relevance score based on matches.
        
        Args:
            query: Preprocessed search query string
            filters: Filter criteria (e.g., {"min_len": 100, "max_len": 200, "filter": "7", "search_limit": 10, "ranked": true}
            
        Returns:
            List of str objects sorted by relevance
        """
        '''
        filters = json.loads(filters)

        try:
            do_ranked_search: bool = bool(filters["ranked"]) if "ranked" in filters else True
        except:
            do_ranked_search: bool = True

        try:
            min_len: int = max(int(filters["min_len"]), 0)
        except:
            min_len = 0

        try:
            max_len: int = min(int(filters["max_len"]), 50000)
        except:
            max_len = 50000

        try:
            species_filter: str = str(filters["filter"])
        except:
            species_filter = ""

        try:
            search_limit: int = min(1, int(filters["search_limit"]))
        except:
            search_limit = MAX_PROTEINS
        '''
        print(f"Executing %s %s search for \"{query}\" with filter \"{species}\", with len = [{min_len}, {max_len}]:"%("unlimited" if search_limit >= MAX_PROTEINS else f"{search_limit}-limited", "ranked" if do_ranked_search else "unranked"))
        if do_ranked_search:
            start_time = datetime.now()
            preliminary_results = protein_rank(query, min_len, max_len, species, search_limit)
            print(f"Preliminary results extracted in " + str(datetime.now() - start_time))
            results = get_protein_names_from_ids([x[0] for x in preliminary_results])
        else:
            start_time = datetime.now()
            preliminary_results = protein_search(query, min_len, max_len, species, search_limit)
            print(f"Preliminary results extracted in " + str(datetime.now() - start_time))
            results = get_protein_names_from_ids(preliminary_results)

        show_results(results)
        return results

        
    
    def _calculate_score(self, doc: Dict[str, Any], query: str) -> float:
        """
        Calculate relevance score for a document.
        
        Scoring criteria:
        - Title exact match: 1.0
        - Title contains query: 0.8
        - Description contains query: 0.5
        - Tags contain query: 0.6
        - Multiple matches increase score
        
        Args:
            doc: Document dictionary
            query: Preprocessed search query (lowercase)
            
        Returns:
            Relevance score between 0 and 1
        """
        score = 0.0
        
        title_lower = doc.get("title", "").lower()
        description_lower = doc.get("description", "").lower()
        tags_lower = [tag.lower() for tag in doc.get("tags", [])]
        
        # Check for exact title match
        if title_lower == query:
            score += 1.0
        # Check if title contains query
        elif query in title_lower:
            score += 0.8
            # Bonus for query at start of title
            if title_lower.startswith(query):
                score += 0.1
        
        # Check description
        if query in description_lower:
            score += 0.5
        
        # Check tags
        for tag in tags_lower:
            if query in tag or tag in query:
                score += 0.6
                break
        
        # Check individual words in query
        query_words = query.split()
        if len(query_words) > 1:
            word_matches = 0
            for word in query_words:
                if len(word) < 3:  # Skip short words
                    continue
                if word in title_lower:
                    word_matches += 0.3
                if word in description_lower:
                    word_matches += 0.1
                for tag in tags_lower:
                    if word in tag:
                        word_matches += 0.2
                        break
            score += min(word_matches, 0.5)  # Cap word match bonus
        
        # Normalize score to 0-1 range
        return min(score, 1.0)
    
    async def get_suggestions(
        self, 
        query: str, 
        limit: int = 5
    ) -> List[SearchSuggestion]:
        """
        Get autocomplete suggestions based on partial query.
        
        Suggests based on:
        - Document titles that start with or contain the query
        - Popular tags that match the query
        
        Note: The query parameter should already be preprocessed by the 
        preprocessing utility before being passed to this method.
        
        Args:
            query: Preprocessed partial search query (lowercase, cleaned)
            limit: Maximum number of suggestions
            
        Returns:
            List of SearchSuggestion objects
        """
        suggestions_map: Dict[str, float] = {}
        
        # Get suggestions from titles
        for doc in self.documents:
            title = doc.get("title", "")
            title_lower = title.lower()
            
            if query in title_lower:
                # Higher score for matches at the start
                score = 0.9 if title_lower.startswith(query) else 0.7
                # Bonus for popularity (based on views)
                views = doc.get("views", 0)
                score += min(views / 10000, 0.1)  # Small bonus for popular docs
                
                suggestions_map[title] = max(suggestions_map.get(title, 0), score)
        
        # Get suggestions from tags
        for doc in self.documents:
            for tag in doc.get("tags", []):
                tag_lower = tag.lower()
                if query in tag_lower:
                    score = 0.8 if tag_lower.startswith(query) else 0.6
                    suggestions_map[tag] = max(suggestions_map.get(tag, 0), score)
        
        # Convert to SearchSuggestion objects and sort by score
        suggestions = [
            SearchSuggestion(text=text, score=score)
            for text, score in suggestions_map.items()
        ]
        suggestions.sort(key=lambda x: x.score or 0, reverse=True)
        
        return suggestions[:limit]
