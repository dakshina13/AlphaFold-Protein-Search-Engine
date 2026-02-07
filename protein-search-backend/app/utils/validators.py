"""
Custom validators and utility functions.
"""

import re
from typing import Optional


def validate_search_query(query: str) -> bool:
    """
    Validate search query string.
    
    Args:
        query: Search query to validate
        
    Returns:
        True if valid, False otherwise
    """
    if not query or len(query.strip()) == 0:
        return False
    
    if len(query) > 500:  # Max query length
        return False
    
    return True


def sanitize_query(query: str) -> str:
    """
    Sanitize search query by removing special characters.
    
    Args:
        query: Raw search query
        
    Returns:
        Sanitized query string
    """
    # Remove potentially harmful characters
    query = query.strip()
    
    # Remove SQL injection attempts (basic protection)
    dangerous_patterns = [';', '--', '/*', '*/', 'xp_', 'sp_']
    for pattern in dangerous_patterns:
        query = query.replace(pattern, '')
    
    return query


def extract_keywords(query: str) -> list[str]:
    """
    Extract keywords from search query.
    
    Args:
        query: Search query string
        
    Returns:
        List of extracted keywords
    """
    # Remove common stop words
    stop_words = {'a', 'an', 'the', 'is', 'are', 'was', 'were', 'in', 'on', 'at', 'to', 'for'}
    
    # Split query into words
    words = re.findall(r'\w+', query.lower())
    
    # Filter out stop words and short words
    keywords = [word for word in words if word not in stop_words and len(word) > 2]
    
    return keywords


def highlight_search_terms(text: str, query: str, max_length: int = 200) -> str:
    """
    Create a snippet of text with search terms highlighted.
    
    Args:
        text: Full text content
        query: Search query
        max_length: Maximum snippet length
        
    Returns:
        Text snippet with highlighted terms
    """
    keywords = extract_keywords(query)
    
    if not keywords:
        return text[:max_length] + ('...' if len(text) > max_length else '')
    
    # Find the first occurrence of any keyword
    text_lower = text.lower()
    first_pos = len(text)
    
    for keyword in keywords:
        pos = text_lower.find(keyword.lower())
        if pos != -1 and pos < first_pos:
            first_pos = pos
    
    # Extract snippet around the keyword
    start = max(0, first_pos - max_length // 2)
    end = min(len(text), start + max_length)
    
    snippet = text[start:end]
    
    if start > 0:
        snippet = '...' + snippet
    if end < len(text):
        snippet = snippet + '...'
    
    return snippet


def calculate_relevance_score(title: str, description: str, query: str) -> float:
    """
    Calculate a simple relevance score for search results.
    
    Args:
        title: Result title
        description: Result description
        query: Search query
        
    Returns:
        Relevance score between 0 and 1
    """
    keywords = extract_keywords(query)
    
    if not keywords:
        return 0.0
    
    score = 0.0
    title_lower = title.lower()
    description_lower = description.lower()
    
    for keyword in keywords:
        # Title matches are worth more
        if keyword in title_lower:
            score += 0.5
        
        # Description matches
        if keyword in description_lower:
            score += 0.2
    
    # Normalize score to 0-1 range
    max_possible_score = len(keywords) * 0.7
    normalized_score = min(score / max_possible_score, 1.0) if max_possible_score > 0 else 0.0
    
    return round(normalized_score, 2)


def format_url(url: str) -> str:
    """
    Ensure URL is properly formatted.
    
    Args:
        url: URL string
        
    Returns:
        Formatted URL
    """
    url = url.strip()
    
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    
    return url


def truncate_text(text: str, max_length: int = 200, suffix: str = '...') -> str:
    """
    Truncate text to specified length.
    
    Args:
        text: Text to truncate
        max_length: Maximum length
        suffix: Suffix to add if truncated
        
    Returns:
        Truncated text
    """
    if len(text) <= max_length:
        return text
    
    return text[:max_length - len(suffix)].strip() + suffix
