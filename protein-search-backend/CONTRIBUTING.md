# Contributing Guide

## Development Setup

### 1. Clone and Setup

```bash
cd search-api-project
conda env create -f environment.yml
conda activate search-api
cp .env.example .env
```

### 2. Install Development Dependencies (Optional)

```bash
conda install black flake8 mypy pytest-cov
```

## Code Style

### Python Style Guide

We follow PEP 8 with these specifications:
- Line length: 100 characters (flexible)
- Use type hints where possible
- Docstrings for all public functions/classes

### Running Linters

```bash
# Format code with black
black app/ tests/

# Check style with flake8
flake8 app/ tests/ --max-line-length=100

# Type checking with mypy
mypy app/
```

## Testing

### Running Tests

```bash
# Run all tests
pytest tests/

# Run with coverage
pytest tests/ --cov=app --cov-report=html

# Run specific test file
pytest tests/test_search.py

# Run specific test
pytest tests/test_search.py::TestSearchEndpoint::test_search_basic_query

# Run with verbose output
pytest tests/ -v -s
```

### Writing Tests

- Place tests in the `tests/` directory
- Name test files with `test_` prefix
- Name test functions with `test_` prefix
- Use descriptive test names
- Group related tests in classes

Example:
```python
class TestSearchEndpoint:
    def test_search_returns_results(self):
        response = client.get("/api/v1/search?q=test")
        assert response.status_code == 200
```

## Project Structure

```
app/
├── main.py          # FastAPI app initialization
├── config.py        # Configuration management
├── models/          # Pydantic models
├── routers/         # API endpoints
├── services/        # Business logic
├── database/        # Database clients
└── utils/           # Helper functions
```

## Adding New Features

### 1. Adding a New Endpoint

1. Create Pydantic models in `app/models/`
2. Add business logic in `app/services/`
3. Create router in `app/routers/`
4. Register router in `app/main.py`
5. Write tests in `tests/`

Example:
```python
# 1. app/models/analytics.py
class AnalyticsResponse(BaseModel):
    total_searches: int
    popular_terms: List[str]

# 2. app/services/analytics_service.py
class AnalyticsService:
    async def get_stats(self):
        # Implementation
        pass

# 3. app/routers/analytics.py
router = APIRouter(prefix="/analytics")

@router.get("/stats")
async def get_stats():
    # Implementation
    pass

# 4. app/main.py
from app.routers import analytics
app.include_router(analytics.router, prefix="/api/v1")

# 5. tests/test_analytics.py
def test_analytics_stats():
    response = client.get("/api/v1/analytics/stats")
    assert response.status_code == 200
```

### 2. Adding Dependencies

```bash
# Install via conda
conda install package-name

# Or via pip (within conda env)
pip install package-name

# Update environment file
conda env export --no-builds > environment.yml

# Update requirements.txt
pip freeze > requirements.txt
```

### 3. Database Changes

Edit `app/database/client.py` to:
- Add new database connections
- Modify connection parameters
- Add connection pooling
- Add query helpers

## Commit Guidelines

### Commit Message Format

```
<type>(<scope>): <subject>

<body>

<footer>
```

Types:
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation changes
- `style`: Code style changes (formatting)
- `refactor`: Code refactoring
- `test`: Adding or updating tests
- `chore`: Maintenance tasks

Examples:
```
feat(search): add fuzzy search support

Implemented Levenshtein distance algorithm for fuzzy matching.
This improves search results for typos and misspellings.

Closes #123
```

```
fix(api): handle empty query parameter

Added validation to return proper error for empty search queries.
```

## Pull Request Process

1. Create a feature branch: `git checkout -b feature/your-feature`
2. Make your changes
3. Write/update tests
4. Run tests: `pytest tests/`
5. Update documentation if needed
6. Commit with descriptive messages
7. Push and create pull request

## Environment Variables

Required:
- `DATABASE_URL`: Database connection string
- `DATABASE_KEY`: Database authentication key (if needed)

Optional:
- `DEBUG`: Enable debug mode (default: False)
- `ALLOWED_ORIGINS`: CORS allowed origins

Never commit `.env` file!

## Debugging

### Using Python Debugger

```python
# Add breakpoint in code
import pdb; pdb.set_trace()

# Or use built-in breakpoint()
breakpoint()
```

### Using VS Code Debugger

Create `.vscode/launch.json`:
```json
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "FastAPI",
            "type": "python",
            "request": "launch",
            "module": "uvicorn",
            "args": [
                "app.main:app",
                "--reload"
            ],
            "jinja": true
        }
    ]
}
```

### Logging

```python
import logging

logger = logging.getLogger(__name__)
logger.info("Information message")
logger.error("Error message")
```

## Common Tasks

### Update All Dependencies

```bash
conda update --all
```

### Export Environment

```bash
# Export to environment.yml (recommended)
conda env export --no-builds > environment.yml

# Export to requirements.txt (backup)
pip freeze > requirements.txt
```

### Remove Environment

```bash
conda deactivate
conda env remove -n search-api
```

## Questions?

- Review the README.md for general documentation
- Check existing tests for examples
- Review FastAPI documentation: https://fastapi.tiangolo.com/

Happy coding! 🚀
