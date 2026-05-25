import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import engine, Base
from app.api.router import api_router

# 1. Setup Logging using Python's logging module
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


# 2. Define lifespan context manager for startup and shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Handles application startup and shutdown events.
    Initializes database schemas and runs Playwright installation.
    """
    logger.info("Initializing application startup...")

    # Startup event: create all DB tables via SQLAlchemy
    logger.info("Creating database tables if not exist...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables initialized successfully.")

    # Print API configuration summary — confirms which search sources are active
    logger.info("=== Lead Discovery Engine — API Configuration ===")
    logger.info(f"  Groq API:       {'✓ configured' if settings.GROQ_API_KEY else '✗ MISSING — AI scoring disabled'}")
    logger.info(f"  SerpAPI:        {'✓ configured' if settings.SERPAPI_KEY else '✗ not set — will skip'}")
    logger.info(f"  Google CSE:     {'✓ configured' if settings.GOOGLE_CSE_KEY else '✗ not set — will skip'}")
    logger.info(f"  Google Maps:    ✗ disabled (GOOGLE_MAPS_API_KEY not configured)")
    logger.info(f"  DuckDuckGo:     ✓ always available (no key needed)")
    logger.info(f"  Search order:   SerpAPI → Google CSE → DuckDuckGo")
    logger.info("=================================================")

    # Startup event: run 'playwright install chromium'
    try:
        logger.info("Verifying and installing Playwright Chromium browser binary...")
        # Start installation asynchronously so startup is fast
        process = await asyncio.create_subprocess_exec(
            "playwright", "install", "chromium",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        if process.returncode == 0:
            logger.info("Playwright Chromium browser installed successfully.")
        else:
            logger.warning(
                f"Playwright installation exited with code {process.returncode}.\n"
                f"Error info: {stderr.decode()}"
            )
    except Exception as e:
        logger.warning(
            f"Could not automatically execute 'playwright install chromium': {str(e)}.\n"
            "Please ensure you run this command manually in the virtual environment."
        )

    yield

    # Shutdown event: dispose of SQLAlchemy connection pool
    logger.info("Cleaning up resources on shutdown...")
    await engine.dispose()
    logger.info("Application shutdown complete.")


# 3. Create FastAPI app with custom lifespan, title, and version
app = FastAPI(
    title="Lead Discovery Engine",
    version="1.0.0",
    description="Backend API for B2B Lead Discovery, deep website scraping, signal extraction, and relevance scoring.",
    lifespan=lifespan
)


# 4. Add CORS middleware allowing all origins for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 5. Mount API router under prefix /api/v1
app.include_router(api_router, prefix="/api/v1")


# 6. Add GET / health check endpoint returning status and version
@app.get("/", tags=["Health"])
async def health_check():
    """
    Health check endpoint to verify backend status.
    """
    return {
        "status": "ok",
        "version": "1.0.0",
        "project": "Lead Discovery Engine"
    }
