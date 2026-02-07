# Quick Start Guide

Get your Search API up and running in 5 minutes!

## Prerequisites

Make sure you have Conda installed:
- Download from: https://docs.conda.io/en/latest/miniconda.html
- Or use Anaconda: https://www.anaconda.com/download

## Step 1: Extract and Navigate

```bash
unzip search-api-project.zip
cd search-api-project
```

## Step 2: Create Conda Environment

```bash
# Create the environment
conda env create -f environment.yml

# This will create an environment named 'ttds-cw3' with all dependencies
```

## Step 3: Activate Environment

```bash
conda activate ttds-cw3
```

You should see `(ttds-cw3)` in your terminal prompt.

## Step 4: Configure Environment (Optional)

The API works immediately with mock data! Configuration is optional:

```bash
# Copy the example environment file (optional)
cp .env.example .env
```

No database setup needed - the API uses sample data from `data/documents.json`!

## Step 5: Start the Server

### Option A: Manual start

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Option B: Custom port

```bash
uvicorn app.main:app --reload --port 5000
```

## Step 6: Verify It's Working

Open your browser and visit:
- **API Docs**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health

You should see the interactive API documentation!

## Step 7: Test the API

### Using the Browser (Swagger UI)

1. Go to http://localhost:8000/docs
2. Click on the `/api/v1/search` endpoint
3. Click "Try it out"
4. Enter a search query (e.g., "test")
5. Click "Execute"

### Using curl

```bash
curl "http://localhost:8000/api/v1/search?q=test&limit=10"
```

### Using Python

```python
import requests

response = requests.get("http://localhost:8000/api/v1/search", params={
    "q": "test",
    "limit": 10
})

print(response.json())
```

## Next Steps

### Customize Mock Data

Edit `data/documents.json` to add your own sample documents:

```json
[
  {
    "id": "new-1",
    "title": "Your Document Title",
    "description": "Your description here",
    "url": "https://example.com/your-doc",
    "category": "your-category",
    "tags": ["tag1", "tag2"],
    "author": "Your Name",
    "published_date": "2024-01-31",
    "views": 100
  }
]
```

### Implement Real Search

Replace the mock data system in `app/services/search_service.py` with:
- Database queries (PostgreSQL, MongoDB, etc.)
- Elasticsearch integration
- Vector search
- Any custom search logic

See the detailed comments in the file for examples!

### Run Tests

```bash
pytest tests/ -v
```

### Deploy to Production

See the "Deployment" section in README.md for production setup instructions.

## Troubleshooting

### "Conda not found"
- Install Conda from https://docs.conda.io/en/latest/miniconda.html
- Restart your terminal after installation

### "Port already in use"
```bash
# Kill the process using port 8000
lsof -ti:8000 | xargs kill -9

# Or use a different port
uvicorn app.main:app --reload --port 8001
```

### "Module not found" errors
```bash
# Make sure environment is activated
conda activate ttds-cw3

# Verify packages are installed
conda list | grep fastapi
```

### Environment activation not working
```bash
# Initialize conda for your shell
conda init bash  # or zsh, fish, etc.

# Restart terminal, then try again
conda activate ttds-cw3
```

## Common Commands

```bash
# Activate environment
conda activate ttds-cw3

# Deactivate environment
conda deactivate

# List all environments
conda env list

# Update packages
conda update --all

# Install new package
pip install package-name

# Run tests
pytest tests/

# Start server
uvicorn app.main:app --reload
```

## Need Help?

- Check the full README.md for detailed documentation
- Review the inline comments in the code
- Visit FastAPI docs: https://fastapi.tiangolo.com/

Happy coding! 🎉
