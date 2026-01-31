# Search API - FastAPI Implementation

A high-performance search API built with FastAPI, using in-memory mock data for demonstration and testing purposes.

## Features

- ✨ Fast and efficient search endpoint with relevance scoring
- 📄 Automatic API documentation (Swagger UI & ReDoc)
- 🔍 Pagination support
- 🎯 Type-safe request/response models
- 🔧 Easy configuration via environment variables
- 🧪 Testing setup included
- 🐍 Conda environment management
- 📁 Mock data system with 20 sample documents
- 🏷️ Category and tag-based filtering
- 💡 Autocomplete suggestions

## Prerequisites

- Conda (Anaconda or Miniconda)
- Python 3.11+

## Project Structure

```
search-api/
├── app/
│   ├── __init__.py
│   ├── main.py              # Application entry point
│   ├── config.py            # Configuration settings
│   ├── models/              # Pydantic models
│   │   ├── __init__.py
│   │   └── search.py
│   ├── routers/             # API route handlers
│   │   ├── __init__.py
│   │   └── search.py
│   ├── services/            # Business logic
│   │   ├── __init__.py
│   │   └── search_service.py
│   └── utils/               # Helper functions
│       ├── __init__.py
│       └── validators.py
├── data/                    # Mock data
│   ├── documents.json       # Sample documents for search
│   └── README.md
├── tests/
│   ├── __init__.py
│   └── test_search.py
├── environment.yml          # Conda environment specification
├── requirements.txt         # Pip requirements (backup)
├── .env.example            # Example environment variables
├── .gitignore
└── README.md
```

## Installation & Setup

### 1. Extract the Project

```bash
unzip search-api-project.zip
cd search-api-project
```

### 2. Create Conda Environment

```bash
# Create environment from environment.yml
conda env create -f environment.yml

# Activate the environment
conda activate search-api
```

### 3. Configure Environment (Optional)

```bash
# Copy the example environment file
cp .env.example .env

# Edit .env with your settings if needed
nano .env  # or use your preferred editor
```

The API works out of the box with mock data, no additional configuration needed!

### 4. Verify Installation

```bash
# Check if all packages are installed
conda list

# You should see fastapi, uvicorn, pydantic-settings, etc.
```

## Running the API

### Development Mode (with auto-reload)

```bash
# Make sure the conda environment is activated
conda activate search-api

# Start the development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Production Mode

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Custom Port

```bash
uvicorn app.main:app --reload --port 5000
```

## Accessing the API

Once the server is running, you can access:

- **API Base URL**: http://localhost:8000
- **Interactive API Docs (Swagger UI)**: http://localhost:8000/docs
- **Alternative Docs (ReDoc)**: http://localhost:8000/redoc
- **Health Check**: http://localhost:8000/health

## API Endpoints

The API provides three core endpoints:

### 1. Search Endpoint

**GET** `/api/v1/search`

Search through documents with relevance scoring and pagination.

**Query Parameters:**
- `q` (required): Search query string
- `limit` (optional): Number of results (default: 10, max: 100)
- `offset` (optional): Pagination offset (default: 0)
- `filters` (optional): JSON string for filtering (e.g., `{"category": "programming"}`)

**Examples:**
```bash
# Basic search
curl "http://localhost:8000/api/v1/search?q=python"

# Search with pagination
curl "http://localhost:8000/api/v1/search?q=python&limit=5&offset=10"

# Search with category filter
curl "http://localhost:8000/api/v1/search?q=machine&filters=%7B%22category%22%3A%22machine-learning%22%7D"
```

**Response:**
```json
{
  "query": "python",
  "total": 5,
  "results": [
    {
      "id": "1",
      "title": "Introduction to Python Programming",
      "description": "Learn the basics of Python...",
      "url": "https://example.com/python-intro",
      "score": 0.95,
      "metadata": {
        "category": "programming",
        "tags": ["python", "programming", "beginners"],
        "author": "Alice Johnson",
        "published_date": "2024-01-15",
        "views": 1250
      }
    }
  ],
  "page": 1,
  "limit": 10
}
```

**Query Preprocessing:**
Both search and suggestions endpoints automatically preprocess queries through `app/utils/preprocessing.py`:
- Whitespace normalization (trim and collapse spaces)
- Lowercase conversion for case-insensitive matching
- Special character removal (SQL injection prevention)
- Length validation

See `app/utils/preprocessing.py` for detailed documentation.

### 2. Search Suggestions (Autocomplete)

**GET** `/api/v1/search/suggestions`

Get autocomplete suggestions based on partial query input.

**Query Parameters:**
- `q` (required): Partial search query
- `limit` (optional): Number of suggestions (default: 5, max: 10)

**Examples:**
```bash
# Get suggestions for partial query
curl "http://localhost:8000/api/v1/search/suggestions?q=pyth"

# Get more suggestions
curl "http://localhost:8000/api/v1/search/suggestions?q=mach&limit=10"
```

**Response:**
```json
{
  "query": "pyth",
  "suggestions": [
    {
      "text": "Introduction to Python Programming",
      "score": 0.95
    },
    {
      "text": "python",
      "score": 0.85
    }
  ]
}
```

### 3. Health Check

**GET** `/health`

Returns server health status for monitoring and uptime checks.

**Example:**
```bash
curl "http://localhost:8000/health"
```

**Response:**
```json
{
  "status": "healthy",
  "service": "Search API",
  "version": "v1"
}
```

## Testing

### Run All Tests

```bash
# Make sure you're in the project root and environment is activated
conda activate search-api
pytest tests/
```

### Run Tests with Coverage

```bash
# Install coverage if not already installed
conda install pytest-cov

# Run tests with coverage report
pytest tests/ --cov=app --cov-report=html
```

### Run Specific Test File

```bash
pytest tests/test_search.py -v
```

## Development Workflow

### 1. Adding a New Endpoint

1. Create a model in `app/models/` if needed
2. Add business logic in `app/services/`
3. Create the route in `app/routers/`
4. Register the router in `app/main.py`

### 2. Adding Dependencies

```bash
# Add new package via conda
conda install package-name

# Or via pip (within conda environment)
pip install package-name

# Update environment.yml
conda env export --no-builds > environment.yml
```

### 3. Database Integration

Edit `app/database/client.py` to configure your database connection. The boilerplate includes Supabase setup, but you can replace it with:
- PostgreSQL (using `asyncpg` or `psycopg2`)
- MongoDB (using `motor`)
- Elasticsearch
- Any other database

## Customization Guide

### Working with Mock Data

The API uses JSON files in the `data/` directory for search operations:

**data/documents.json** - Contains sample documents with:
- id, title, description, url
- category, tags, author
- published_date, views

To customize:
1. Edit `data/documents.json`
2. Add/remove/modify documents
3. Restart the API server

### Implementing Real Search Logic

Replace the mock data system in `app/services/search_service.py`:

```python
class SearchService:
    def __init__(self):
        # Replace with your database connection
        self.db = your_database_client()
    
    async def _execute_search(self, query, filters):
        # Implement your search logic here
        # Examples:
        # - Database full-text search
        # - Elasticsearch queries
        # - Vector similarity search
        pass
```

### Adding Custom Filters

The API supports category and tag filtering. To add more:

1. Update the filter logic in `search_service.py`:
```python
if filters:
    if "author" in filters:
        # Add author filtering logic
        pass
```

2. Update API documentation in the router

## Troubleshooting

### Port Already in Use

```bash
# Find and kill the process using port 8000
lsof -ti:8000 | xargs kill -9

# Or use a different port
uvicorn app.main:app --reload --port 8001
```

### Conda Environment Issues

```bash
# Remove and recreate environment
conda env remove -n search-api
conda env create -f environment.yml
```

### Import Errors

Make sure you're running from the project root directory and the conda environment is activated:

```bash
conda activate search-api
python -c "import fastapi; print(fastapi.__version__)"
```

## Environment Management

### Updating Conda Environment

```bash
# Update all packages
conda update --all

# Update specific package
conda update fastapi

# Export current environment
conda env export --no-builds > environment.yml
```

### Deactivating Environment

```bash
conda deactivate
```

### Removing Environment

```bash
conda env remove -n search-api
```

## Deployment

### Using Docker (Optional)

Create a `Dockerfile`:

```dockerfile
FROM continuumio/miniconda3

WORKDIR /app

COPY environment.yml .
RUN conda env create -f environment.yml

COPY . .

SHELL ["conda", "run", "-n", "search-api", "/bin/bash", "-c"]

EXPOSE 8000

CMD ["conda", "run", "-n", "search-api", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Production Checklist

- [ ] Set `DEBUG=False` in `.env`
- [ ] Configure production database
- [ ] Set up proper CORS origins
- [ ] Use environment variables for secrets
- [ ] Set up logging
- [ ] Configure rate limiting
- [ ] Use a production-grade server (Gunicorn + Uvicorn workers)
- [ ] Set up monitoring and health checks

## Performance Tips

1. **Use async/await** for I/O operations
2. **Enable response caching** for frequently accessed data
3. **Add database indexes** on searchable fields
4. **Use connection pooling** for database connections
5. **Implement rate limiting** to prevent abuse

## Resources

- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [Conda Documentation](https://docs.conda.io/)
- [Pydantic Documentation](https://docs.pydantic.dev/)
- [Uvicorn Documentation](https://www.uvicorn.org/)

## License

MIT License - feel free to use this boilerplate for your projects!

## Support

For issues and questions:
1. Check the troubleshooting section
2. Review FastAPI documentation
3. Check existing GitHub issues

---

**Happy Coding! 🚀**
