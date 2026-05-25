"""
maps_harvester.py — Google Maps / Places harvester.

STATUS: DISABLED — GOOGLE_MAPS_API_KEY and GEOAPIFY_KEY are not configured
for this deployment. All functions return empty lists gracefully.

To re-enable: add GOOGLE_MAPS_API_KEY to your .env file and restore the
harvesting logic from the git history.
"""
import logging
from typing import Callable, Optional

from app.core.platform_detector import HarvestedCompany

logger = logging.getLogger(__name__)


async def harvest_google_maps(
    queries: list[str],
    product: str,
    location: str = "Coimbatore",
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    Google Maps harvesting is disabled — GOOGLE_MAPS_API_KEY not configured.
    Returns empty list gracefully so the pipeline continues without error.

    To use Google Maps: add GOOGLE_MAPS_API_KEY to your .env file.
    Alternatively, submit a direct company URL or use IndiaMART / Tradeindia instead.
    """
    logger.info(
        "Google Maps harvester skipped — GOOGLE_MAPS_API_KEY not configured. "
        "Submit a direct company URL or use IndiaMART/Tradeindia instead."
    )
    return []
