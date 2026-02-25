# Search API - FastAPI Implementation

A high-performance search API built with FastAPI.

## Prerequisites

- Conda (Anaconda or Miniconda)
- Python 3.11+

## Project Structure

```
ttds-cw3/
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
conda activate ttds-cw3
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
conda activate ttds-cw3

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

**Special Character Encodings:**
`&` → `%26`
`^` → `%5E`
`|` → `%7C`
`!` → `%21`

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