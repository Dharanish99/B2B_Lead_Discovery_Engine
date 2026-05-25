"""
startup_harvester.py — Harvests company data from startup databases.

Supported platforms: Tracxn, Crunchbase

Both are semi-protected. Strategy: Google CSE indirect search to find
company profile URLs on these platforms, then extract the company's
actual website (not the Tracxn/Crunchbase page) for deep scraping.
"""
import asyncio
import logging
import random
import re
import urllib.parse
from typing import Callable, Optional

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.core.platform_detector import HarvestedCompany
from app.core.pre_filter import pre_filter_companies_bulk

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_TRACXN_PATTERN = re.compile(r"tracxn\.com/a/companies/.+", re.IGNORECASE)
_CRUNCHBASE_PATTERN = re.compile(r"crunchbase\.com/organization/.+", re.IGNORECASE)


# =============================================================================
# SHARED SEARCH HELPER (reuses directory_harvester's full fallback chain)
# =============================================================================

async def _search_indirect(
    query: str, site: str, max_results: int = 10
) -> list[dict]:
    """
    Indirect search via the full 4-tier fallback chain:
    SerpAPI → Google CSE → Brave → DuckDuckGo.
    Prepends site:{site} to the query when site is provided.
    """
    from app.core.harvesters.directory_harvester import _search_with_fallback
    full_query = f"site:{site} {query}" if site else query
    return await _search_with_fallback(full_query, max_results=max_results)


# =============================================================================
# EXTRACT REAL WEBSITE FROM PROFILE PAGE
# =============================================================================

async def _extract_website_from_tracxn(profile_url: str) -> Optional[str]:
    """
    Scrape a Tracxn company profile page to find the 'Visit Website' link.
    Tracxn serves most info as static HTML for logged-out users.
    """
    try:
        async with httpx.AsyncClient(headers=_HEADERS, timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(profile_url)
        soup = BeautifulSoup(resp.text, "lxml")
        # Look for "Visit Website" or "Website" links
        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True).lower()
            href = a["href"]
            if ("website" in text or "visit" in text) and href.startswith("http"):
                domain = urllib.parse.urlparse(href).netloc
                if "tracxn.com" not in domain and domain:
                    return href
        # Fallback: look for external links in profile
        for a in soup.find_all("a", href=re.compile(r"^https?://(?!tracxn)")):
            href = a["href"]
            domain = urllib.parse.urlparse(href).netloc
            if domain and "tracxn.com" not in domain:
                return href
    except Exception as e:
        logger.debug(f"Failed to extract website from Tracxn profile '{profile_url}': {e}")
    return None


async def _extract_website_from_crunchbase(profile_url: str) -> Optional[str]:
    """
    Scrape a Crunchbase company page (static-ish HTML for public companies).
    """
    try:
        async with httpx.AsyncClient(headers=_HEADERS, timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(profile_url)
        soup = BeautifulSoup(resp.text, "lxml")
        for a in soup.find_all("a", href=re.compile(r"^https?://(?!crunchbase)")):
            href = a["href"]
            domain = urllib.parse.urlparse(href).netloc
            if domain and "crunchbase.com" not in domain:
                return href
    except Exception as e:
        logger.debug(f"Failed to extract website from Crunchbase profile '{profile_url}': {e}")
    return None


# =============================================================================
# TRACXN HARVESTER
# =============================================================================

async def harvest_tracxn(
    queries: list[str],
    product: str,
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    Harvests companies from Tracxn via indirect Google CSE search.
    For each Tracxn profile URL found, extracts the company's real website.
    """
    logger.info(f"Harvesting Tracxn for product='{product}'")
    seen_profile_urls: set[str] = set()
    seen_websites: set[str] = set()
    companies: list[HarvestedCompany] = []

    for i, query in enumerate(queries):
        if len(companies) >= max_company_urls:
            break
        if progress_callback:
            await progress_callback(int((i / len(queries)) * 60), f"Searching Tracxn: '{query}'...")

        results = await _search_indirect(f"{query} company", site="tracxn.com", max_results=10)
        await asyncio.sleep(random.uniform(1.0, 2.0))

        for r in results:
            url = r.get("url", "")
            if not url or not _TRACXN_PATTERN.search(url) or url in seen_profile_urls:
                continue
            seen_profile_urls.add(url)

            # Extract the company's real website from their Tracxn profile
            await asyncio.sleep(random.uniform(1.5, 2.5))
            website = await _extract_website_from_tracxn(url)
            if not website or website in seen_websites:
                continue
            seen_websites.add(website)

            name = r.get("title", "Unknown").split(" - ")[0].split(" | ")[0].strip()
            companies.append(HarvestedCompany(
                name=name,
                profile_url=website,
                source_platform="tracxn.com",
                snippet=r.get("snippet", ""),
                location="",
                rating=None,
                initial_relevance="unknown",
            ))
            logger.info(f"Tracxn → Company: '{name}' → {website}")

    # Pre-filter
    if companies:
        pairs = [(c.name, c.snippet) for c in companies]
        verdicts = await pre_filter_companies_bulk(pairs, product=product)
        for c, v in zip(companies, verdicts):
            c.initial_relevance = v
        companies = [c for c in companies if c.initial_relevance != "low"]
        order = {"high": 0, "medium": 1, "unknown": 2}
        companies.sort(key=lambda c: order.get(c.initial_relevance, 3))

    logger.info(f"Tracxn: {len(companies)} companies after pre-filter")
    return companies[:max_company_urls]


# =============================================================================
# CRUNCHBASE HARVESTER
# =============================================================================

async def harvest_crunchbase(
    queries: list[str],
    product: str,
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    Harvests companies from Crunchbase via indirect Google CSE search.
    """
    logger.info(f"Harvesting Crunchbase for product='{product}'")
    seen_profile_urls: set[str] = set()
    seen_websites: set[str] = set()
    companies: list[HarvestedCompany] = []

    for i, query in enumerate(queries):
        if len(companies) >= max_company_urls:
            break
        results = await _search_indirect(query, site="crunchbase.com/organization", max_results=10)
        await asyncio.sleep(random.uniform(1.0, 2.0))

        for r in results:
            url = r.get("url", "")
            if not url or not _CRUNCHBASE_PATTERN.search(url) or url in seen_profile_urls:
                continue
            seen_profile_urls.add(url)

            await asyncio.sleep(random.uniform(1.5, 2.5))
            website = await _extract_website_from_crunchbase(url)
            if not website or website in seen_websites:
                continue
            seen_websites.add(website)

            name = r.get("title", "Unknown").split(" - ")[0].strip()
            companies.append(HarvestedCompany(
                name=name,
                profile_url=website,
                source_platform="crunchbase.com",
                snippet=r.get("snippet", ""),
                location="",
                rating=None,
                initial_relevance="unknown",
            ))

    # Pre-filter
    if companies:
        pairs = [(c.name, c.snippet) for c in companies]
        verdicts = await pre_filter_companies_bulk(pairs, product=product)
        for c, v in zip(companies, verdicts):
            c.initial_relevance = v
        companies = [c for c in companies if c.initial_relevance != "low"]

    logger.info(f"Crunchbase: {len(companies)} companies after pre-filter")
    return companies[:max_company_urls]
