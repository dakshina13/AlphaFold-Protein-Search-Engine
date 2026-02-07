# Mock Data

This directory contains mock documents used for search functionality.

## Files

### documents.json
Contains 20 sample documents with the following structure:
- **id**: Unique identifier
- **title**: Document title
- **description**: Full description
- **url**: Document URL
- **category**: Document category
- **tags**: List of relevant tags
- **author**: Author name
- **published_date**: Publication date
- **views**: View count

## Categories
- programming
- machine-learning
- web-development
- data-science
- devops
- tools
- database
- cloud
- security
- project-management
- design
- blockchain
- testing
- mobile-development

## Usage

The search service loads these documents and performs in-memory search operations including:
- Full-text search across title, description, and tags
- Category filtering
- Tag-based filtering
- Relevance scoring

## Customization

To add your own documents:
1. Edit `documents.json`
2. Follow the same structure
3. Restart the API server

The API will automatically load the updated documents.
