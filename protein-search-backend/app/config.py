"""
Application configuration management using pydantic-settings.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import List
import os


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    """
    app_name: str = "Search API"
    debug: bool = False
    api_version: str = "v1"
    
    # CORS Configuration
    allowed_origins: List[str] = ["http://localhost:3000","https://protein-search-ttds.vercel.app"]
    
    # Google Cloud credentials path
    google_application_credentials: str = "credentials/gcp-service-account.json"
    
    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """
    Create and cache settings instance.
    This ensures settings are loaded only once.
    """
    settings = Settings()
    
    # Set environment variable for Google Cloud
    if settings.google_application_credentials and os.path.exists(settings.google_application_credentials):
        os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = settings.google_application_credentials
    
    return settings