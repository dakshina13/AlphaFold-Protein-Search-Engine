"""
Search service - Business logic for search operations using mock data.
"""

import json
import os
from typing import List, Tuple, Optional, Dict, Any
from app.models.search import SearchResultItem, SearchSuggestion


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
            return documents
            
        except Exception as e:
            print(f"⚠️  Failed to load documents: {e}")
            return []
    
    async def search(
        self, 
        query: str, 
        limit: int = 10, 
        offset: int = 0,
        filters: Optional[Dict[str, Any]] = None
    ) -> Tuple[List[SearchResultItem], int]:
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
        """
        Execute the search query against mock documents.
        
        Performs full-text search across title, description, and tags.
        Calculates relevance score based on matches.
        
        Note: Expects preprocessed query (lowercase, cleaned).
        
        Args:
            query: Preprocessed search query string
            filters: Filter criteria (e.g., category, tags)
            
        Returns:
            List of SearchResultItem objects sorted by relevance
        """
        results = []
        
        for doc in self.documents:
            # Apply filters if provided
            if filters:
                skip = False
                for key, value in filters.items():
                    if key == "category":
                        if doc.get("category") != value:
                            skip = True
                            break
                    elif key == "tag":
                        if value.lower() not in [t.lower() for t in doc.get("tags", [])]:
                            skip = True
                            break
                
                if skip:
                    continue
            
            # Calculate relevance score (query is already lowercase from preprocessing)
            score = self._calculate_score(doc, query)
            
            if score > 0:  # Only include documents with some relevance
                results.append(
                    SearchResultItem(
                        id=doc["id"],
                        title=doc["title"],
                        description=doc["description"],
                        url=doc["url"],
                        score=score,
                        metadata={
                            "category": doc.get("category", ""),
                            "tags": doc.get("tags", []),
                            "author": doc.get("author", ""),
                            "published_date": doc.get("published_date", ""),
                            "views": doc.get("views", 0)
                        }
                    )
                )
        
        # Sort by relevance score (highest first)
        results.sort(key=lambda x: x.score or 0, reverse=True)
        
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
