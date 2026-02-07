"""
Application configuration management using pydantic-settings.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import List


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    """
    app_name: str = "Search API"
    debug: bool = False
    api_version: str = "v1"
    
    # CORS Configuration
    allowed_origins: List[str] = ["http://localhost:3000"]
    
    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """
    Create and cache settings instance.
    This ensures settings are loaded only once.
    """
    return Settings()
