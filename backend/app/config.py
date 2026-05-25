from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application settings configured via environment variables.
    Loads settings from .env file when available.
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # --- Core AI & DB ---
    GROQ_API_KEY: str = Field(default="", description="Groq API Key for LLM scoring (required)")
    TOGETHER_API_KEY: Optional[str] = Field(default=None, description="Together AI Fallback API Key")
    DATABASE_URL: str = Field(default="sqlite+aiosqlite:///./leads.db", description="Database connection string")

    # --- Scraping limits ---
    MAX_PAGES_PER_DOMAIN: int = Field(default=15, description="Maximum internal pages to follow per company")
    MAX_PDF_PAGES: int = Field(default=5, description="Maximum PDF pages to extract content from")
    REQUEST_TIMEOUT: int = Field(default=20, description="HTTP timeout in seconds for domain scraping requests")
    MAX_CONCURRENT_SCRAPERS: int = Field(default=5, description="Max concurrent scrapers running concurrently")
    LOG_LEVEL: str = Field(default="INFO", description="Log level for python logger")

    # --- Platform harvesting search APIs ---
    # Search priority: SerpAPI → Google CSE → DuckDuckGo (built-in, no key needed)

    # SerpAPI: free tier = 100 searches/month. Get at: https://serpapi.com
    # PRIMARY — returns real Google results as JSON; no bot detection.
    SERPAPI_KEY: str = Field(default="", description="SerpAPI key (primary search — 100 free/month)")

    # Google Custom Search: free tier = 100 queries/day.
    # Get key at: https://console.cloud.google.com → Custom Search API
    # Get CX ID at: https://programmablesearchengine.google.com
    GOOGLE_CSE_KEY: str = Field(default="", description="Google Custom Search API key")
    GOOGLE_CSE_ID: str = Field(default="", description="Google Custom Search Engine ID")

    # Google Maps, Geoapify, and Brave Search are NOT configured for this deployment.
    # Their harvester functions return empty lists gracefully if called.

    # --- Harvesting limits ---
    MAX_HARVEST_RESULTS: int = Field(default=40, description="Max companies to harvest per platform run before pre-filtering")
    PRE_FILTER_BATCH_SIZE: int = Field(default=10, description="Number of companies to batch per LLM pre-filter call")


# Global Settings instance
settings = Settings()
