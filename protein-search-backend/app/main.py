"""
FastAPI application entry point.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import get_settings
from app.routers import search
from app.routers import protein  # Add this import
import logging
logging.basicConfig(
    level=logging.INFO,
    filename="/var/log/myapp/app.log",
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('server.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

settings = get_settings()

# Initialize FastAPI application
app = FastAPI(
    title=settings.app_name,
    version=settings.api_version,
    debug=settings.debug,
    description="High-performance search API for web applications",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Configure CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(search.router)
app.include_router(protein.router)


@app.get("/")
async def root():
    """
    Root endpoint - API information.
    """
    return {
        "message": f"Welcome to {settings.app_name}",
        "version": settings.api_version,
        "docs": "/docs",
        "health": "/health"
    }


@app.get("/health")
async def health_check():
    """
    Health check endpoint for monitoring.
    """
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.api_version
    }


# Optional: Add startup and shutdown events
@app.on_event("startup")
async def startup_event():
    """
    Execute on application startup.
    """
    logger.info(f"{settings.app_name} is starting up...")
    logger.info(f"API Documentation: http://localhost:8000/docs")


@app.on_event("shutdown")
async def shutdown_event():
    """
    Execute on application shutdown.
    """
    logger.info(f"{settings.app_name} is shutting down...")
