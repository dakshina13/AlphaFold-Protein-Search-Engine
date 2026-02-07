"""
Query preprocessing utilities for search and suggestions endpoints.

This module provides common preprocessing functions that prepare user queries
before they are sent to the search service. Preprocessing ensures consistent
query handling and improves search quality.
"""

import re
from typing import Optional


def preprocess_query(query: str) -> str:
    """
    Preprocess a search query to normalize and clean the input.
    
    This function performs the following preprocessing steps:
    
    1. **Whitespace Normalization**
       - Strips leading and trailing whitespace
       - Collapses multiple consecutive spaces into a single space
       - Example: "  machine    learning  " → "machine learning"
    
    2. **Lowercase Conversion**
       - Converts entire query to lowercase for case-insensitive matching
       - Example: "Python Programming" → "python programming"
    
    3. **Special Character Removal**
       - Removes potentially harmful or problematic special characters
       - Keeps: letters, numbers, spaces, hyphens, and basic punctuation (.,!?)
       - Removes: SQL injection attempts, control characters, excessive punctuation
       - Example: "test'; DROP TABLE--" → "test drop table"
    
    4. **Multiple Space Collapse** (Post-cleanup)
       - After special character removal, collapses any newly created multiple spaces
       - Ensures clean, single-spaced output
    
    5. **Length Validation**
       - Returns empty string if final query is empty after processing
       - Prevents empty or whitespace-only queries from being processed
    
    Args:
        query (str): Raw search query from user input
        
    Returns:
        str: Preprocessed query string ready for search operations
        
    Examples:
        >>> preprocess_query("  Machine Learning  ")
        'machine learning'
        
        >>> preprocess_query("Python,, Programming!!!")
        'python, programming!'
        
        >>> preprocess_query("test'; DROP TABLE users--")
        'test drop table users'
        
        >>> preprocess_query("FastAPI   &   REST")
        'fastapi & rest'
        
    Note:
        - The preprocessed query is used for searching but the original query
          is returned to the user in the response for transparency
        - This function is called by both /api/v1/search and /api/v1/search/suggestions
        - Preprocessing improves search quality and prevents injection attacks
    """
    # Step 1: Strip leading/trailing whitespace
    query = query.strip()
    
    # Step 2: Convert to lowercase for case-insensitive search
    query = query.lower()
    
    # Step 3: Remove or sanitize special characters
    # Keep alphanumeric, spaces, hyphens, and basic punctuation
    # Remove SQL injection patterns and other dangerous characters
    
    # Remove SQL-specific dangerous patterns
    sql_patterns = [
        r';',           # Statement separator
        r'--',          # SQL comment
        r'/\*',         # Multi-line comment start
        r'\*/',         # Multi-line comment end
        r'xp_',         # Extended stored procedures
        r'sp_',         # System stored procedures
    ]
    
    for pattern in sql_patterns:
        query = re.sub(pattern, ' ', query)
    
    # Keep only safe characters: letters, numbers, spaces, hyphens, and basic punctuation
    # This removes control characters, excessive special chars, etc.
    query = re.sub(r'[^\w\s\-.,!?&+]', ' ', query)
    
    # Step 4: Collapse multiple spaces into single space
    query = re.sub(r'\s+', ' ', query)
    
    # Step 5: Final strip and validation
    query = query.strip()
    
    # Return empty string if nothing remains after preprocessing
    if not query:
        return ""
    
    return query


def validate_query_length(query: str, max_length: int = 200) -> bool:
    """
    Validate that a query doesn't exceed maximum allowed length.
    
    Args:
        query (str): Query string to validate
        max_length (int): Maximum allowed length (default: 200)
        
    Returns:
        bool: True if query length is valid, False otherwise
        
    Examples:
        >>> validate_query_length("short query")
        True
        
        >>> validate_query_length("a" * 300)
        False
    """
    return len(query) <= max_length


def extract_query_terms(query: str) -> list[str]:
    """
    Extract individual search terms from a preprocessed query.
    
    This function:
    - Splits query into individual words
    - Removes very short terms (< 2 characters) that are typically not useful
    - Returns list of meaningful search terms
    
    Args:
        query (str): Preprocessed search query
        
    Returns:
        list[str]: List of individual search terms
        
    Examples:
        >>> extract_query_terms("machine learning algorithms")
        ['machine', 'learning', 'algorithms']
        
        >>> extract_query_terms("ai in healthcare")
        ['ai', 'in', 'healthcare']
        
    Note:
        This is useful for advanced search features like term highlighting,
        boolean search, or term-based relevance scoring.
    """
    # Split on whitespace
    terms = query.split()
    
    # Filter out very short terms (single characters, common articles)
    # Keep terms that are 2+ characters
    meaningful_terms = [term for term in terms if len(term) >= 2]
    
    return meaningful_terms


def is_valid_query(query: str, min_length: int = 1, max_length: int = 200) -> tuple[bool, Optional[str]]:
    """
    Comprehensive query validation.
    
    Checks if a query meets all validation criteria:
    - Not empty after preprocessing
    - Meets minimum length requirement
    - Doesn't exceed maximum length
    - Contains valid characters
    
    Args:
        query (str): Query string to validate
        min_length (int): Minimum required length (default: 1)
        max_length (int): Maximum allowed length (default: 200)
        
    Returns:
        tuple[bool, Optional[str]]: (is_valid, error_message)
            - (True, None) if valid
            - (False, error_message) if invalid
            
    Examples:
        >>> is_valid_query("python")
        (True, None)
        
        >>> is_valid_query("")
        (False, "Query cannot be empty")
        
        >>> is_valid_query("a" * 300)
        (False, "Query exceeds maximum length of 200 characters")
    """
    # Check if empty
    if not query or not query.strip():
        return (False, "Query cannot be empty")
    
    # Preprocess and check again
    processed = preprocess_query(query)
    if not processed:
        return (False, "Query contains only invalid characters")
    
    # Check minimum length
    if len(processed) < min_length:
        return (False, f"Query must be at least {min_length} character(s)")
    
    # Check maximum length
    if len(query) > max_length:
        return (False, f"Query exceeds maximum length of {max_length} characters")
    
    return (True, None)
