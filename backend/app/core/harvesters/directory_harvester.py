"""
directory_harvester.py — Harvests company URLs from B2B directories.

Supported platforms: IndiaMART, Tradeindia, Exportersindia, JustDial

SEARCH PRIORITY CHAIN (same for all harvesters):
  1. SerpAPI              (primary — real Google results; 100 free searches/month)
  2. Google Custom Search (secondary — 100 free/day; requires CSE key + ID)
  3. DuckDuckGo HTML      (zero API key required — always available as last resort)

All harvesters NEVER raise unhandled exceptions — errors are logged and an
empty list is returned, allowing the pipeline to continue gracefully.
"""
import asyncio
import logging
import random
import re
import urllib.parse
from typing import Callable, Optional
from urllib.parse import urlparse, parse_qs, unquote

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.core.platform_detector import HarvestedCompany
from app.core.pre_filter import pre_filter_companies_bulk

logger = logging.getLogger(__name__)

# Full browser headers — used for direct scraping (Tradeindia, ExportersIndia)
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
}

# DDG-specific headers — must closely match a real browser session
_DDG_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;"
              "q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://duckduckgo.com/",
    "Origin": "https://duckduckgo.com",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Cache-Control": "max-age=0",
}

# URL pattern filters for Tradeindia / ExportersIndia / JustDial
_TRADEINDIA_PATTERN = re.compile(r"tradeindia\.com/[a-z0-9\-]+/", re.IGNORECASE)
_EXPORTERSINDIA_PATTERN = re.compile(r"exportersindia\.com/[a-z0-9\-]+/", re.IGNORECASE)
_JUSTDIAL_PATTERN = re.compile(r"justdial\.com/.+/[A-Z0-9\-]+", re.IGNORECASE)


# =============================================================================
# PLATFORM URL VALIDATORS  (permissive — only reject known bad paths)
# =============================================================================

def _is_valid_indiamart_company_url(url: str) -> bool:
    """
    Accept any IndiaMART URL that looks like a company profile page.
    Rejects: search/category/blog/login/static pages.
    The old regex was too strict — it rejected valid URLs with subpaths.
    """
    _REJECT_PATHS = {
        "/search", "/search.mp", "/cat", "/category",
        "/blog", "/login", "/register", "/about",
        "/sitemap", "/terms", "/privacy", "/buy", "/sell", "/dir",
    }
    try:
        parsed = urlparse(url.lower())
        if "indiamart.com" not in parsed.netloc:
            return False
        path = parsed.path.rstrip("/")
        if not path:
            return False  # root domain — not a company page
        for reject in _REJECT_PATHS:
            if path.startswith(reject):
                return False
        # A company profile has at least one non-empty path segment
        parts = [p for p in path.split("/") if p]
        return len(parts) >= 1
    except Exception:
        return False


def _is_valid_tradeindia_company_url(url: str) -> bool:
    """Accept Tradeindia company profile URLs; reject search/category pages."""
    try:
        parsed = urlparse(url.lower())
        if "tradeindia.com" not in parsed.netloc:
            return False
        path = parsed.path.rstrip("/")
        if not path or path in ("/", "/search", "/search/"):
            return False
        parts = [p for p in path.split("/") if p]
        return len(parts) >= 1
    except Exception:
        return False


def _extract_domain(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


# =============================================================================
# SEARCH HELPER 1: SerpAPI  (primary — real Google results, no bot detection)
# =============================================================================

async def _serpapi_search(query: str, max_results: int = 10) -> list[dict]:
    """
    SerpAPI — returns real Google search results as JSON.
    Free tier: 100 searches/month. No bot detection issues.
    Get a free key at: https://serpapi.com
    Returns list of {"title": ..., "url": ..., "snippet": ...} dicts.
    """
    if not settings.SERPAPI_KEY:
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                "https://serpapi.com/search",
                params={
                    "q": query,
                    "api_key": settings.SERPAPI_KEY,
                    "engine": "google",
                    "num": max_results,
                    "gl": "in",   # India-first results
                    "hl": "en",
                },
            )
            response.raise_for_status()
        data = response.json()
        results = []
        for item in data.get("organic_results", []):
            link = item.get("link", "")
            if link:
                results.append({
                    "title": item.get("title", ""),
                    "url": link,
                    "snippet": item.get("snippet", ""),
                })
        logger.info(f"SerpAPI: {len(results)} results for '{query}'")
        return results
    except Exception as e:
        logger.error(f"SerpAPI failed for '{query}': {e}")
        return []


# =============================================================================
# SEARCH HELPER 2: Google Custom Search
# =============================================================================

async def _google_cse_search(query: str, site: Optional[str] = None, max_results: int = 10) -> list[dict]:
    """
    Google Custom Search API. Returns list of {"title", "url", "snippet"} dicts.
    """
    if not (settings.GOOGLE_CSE_KEY and settings.GOOGLE_CSE_ID):
        return []
    try:
        full_query = f"site:{site} {query}" if site else query
        params = {
            "key": settings.GOOGLE_CSE_KEY,
            "cx": settings.GOOGLE_CSE_ID,
            "q": full_query,
            "num": min(max_results, 10),
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://customsearch.googleapis.com/customsearch/v1",
                params=params,
            )
            resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("items", []):
            results.append({
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
            })
        logger.info(f"Google CSE: {len(results)} results for '{full_query}'")
        return results
    except Exception as e:
        logger.warning(f"Google CSE failed for '{query}': {e}")
        return []


# =============================================================================
# SEARCH HELPER 3: Brave Search — DISABLED (key not configured)
# =============================================================================
# _brave_search() has been removed. Brave Search API is not in use.
# The fallback chain is: SerpAPI → Google CSE → DuckDuckGo.


# =============================================================================
# SEARCH HELPER 4: DuckDuckGo HTML  (zero-key universal fallback)
# =============================================================================

async def _duckduckgo_search(query: str, max_results: int = 10) -> list[dict]:
    """
    DuckDuckGo HTML search — zero API key required.
    Uses full browser headers + session cookie priming to avoid bot detection.
    DDG blocks bare requests; we must simulate a real browser session.
    Returns list of {"title": ..., "url": ..., "snippet": ...} dicts.
    """
    # Random delay — DDG rate-limits aggressive crawlers
    await asyncio.sleep(random.uniform(2.5, 4.5))

    try:
        async with httpx.AsyncClient(
            headers=_DDG_HEADERS,
            follow_redirects=True,
            timeout=20.0,
        ) as client:
            # Step 1: Hit DDG homepage first to get session cookies
            # (DDG requires a valid session before HTML search works)
            await client.get("https://duckduckgo.com/")
            await asyncio.sleep(random.uniform(1.0, 2.0))

            # Step 2: POST to the HTML search endpoint
            response = await client.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query, "b": "", "kl": "in-en"},
                headers={**_DDG_HEADERS, "Content-Type": "application/x-www-form-urlencoded"},
            )

            if response.status_code != 200:
                logger.warning(f"DDG returned HTTP {response.status_code} for query: '{query}'")
                return []

        soup = BeautifulSoup(response.text, "lxml")
        results = []

        for result in soup.select("div.result"):
            link_tag = result.select_one("a.result__a")
            snippet_tag = result.select_one("a.result__snippet")

            if not link_tag:
                continue

            href = link_tag.get("href", "")

            # DDG wraps URLs in a redirect — extract the real URL
            # Format: //duckduckgo.com/l/?uddg=https%3A%2F%2F...
            if "uddg=" in href:
                parsed_href = urlparse(href)
                real_url = parse_qs(parsed_href.query).get("uddg", [None])[0]
                if real_url:
                    href = unquote(real_url)

            if not href.startswith("http"):
                continue

            results.append({
                "title": link_tag.get_text(strip=True),
                "url": href,
                "snippet": snippet_tag.get_text(strip=True) if snippet_tag else "",
            })

            if len(results) >= max_results:
                break

        logger.info(f"DDG: {len(results)} results for '{query}'")
        return results

    except Exception as e:
        logger.error(f"DDG search failed for '{query}': {e}")
        return []


# =============================================================================
# UNIFIED SEARCH  (SerpAPI → Google CSE → DuckDuckGo)
# =============================================================================

async def _search_with_fallback(query: str, max_results: int = 10) -> list[dict]:
    """
    Runs the 3-tier search fallback chain for a given query.
    SerpAPI → Google CSE → DuckDuckGo.
    Returns the first non-empty result list.
    """
    results = await _serpapi_search(query, max_results)
    if results:
        return results

    results = await _google_cse_search(query, max_results=max_results)
    if results:
        return results

    return await _duckduckgo_search(query, max_results)


# =============================================================================
# INDIAMART HARVESTER
# =============================================================================

async def harvest_indiamart(
    queries: list[str],
    product: str,
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    IndiaMART is Cloudflare-protected — never fetch it directly.
    Strategy: indirect search (SerpAPI / Google CSE / DDG) with site:indiamart.com.
    Search engines have indexed all IndiaMART company pages; we get results as JSON.
    """
    logger.info(f"Starting IndiaMART harvest. product='{product}', queries={queries}")
    seen_slugs: set[str] = set()
    raw_companies: list[dict] = []

    for i, query in enumerate(queries):
        if len(raw_companies) >= max_company_urls * 2:
            break
        if progress_callback:
            await progress_callback(int((i / len(queries)) * 80), f"Searching IndiaMART: '{query}'...")

        site_query = f"site:indiamart.com {query}"
        logger.info(f"IndiaMART search query: '{site_query}'")

        results = await _search_with_fallback(site_query, max_results=10)
        logger.info(f"Raw results for '{query}': {len(results)} items")

        for r in results:
            url = r.get("url", "")
            title = r.get("title", "")
            logger.debug(f"  Candidate URL: {url} | Title: {title[:60]}")

            if not url or not _is_valid_indiamart_company_url(url):
                logger.debug(f"  REJECTED (invalid URL): {url}")
                continue

            slug = url.rstrip("/").split("/")[-1]
            if slug in seen_slugs or slug in {"search", "buy", "sell", "dir", ""}:
                logger.debug(f"  REJECTED (duplicate/bad slug): {slug}")
                continue

            seen_slugs.add(slug)
            raw_companies.append(r)
            logger.debug(f"  ACCEPTED: {url}")

        logger.info(f"Valid company URLs after filter for '{query}': {len(raw_companies)} total so far")
        await asyncio.sleep(random.uniform(1.0, 2.0))

    logger.info(f"IndiaMART: {len(raw_companies)} total valid companies before pre-filter")
    return await _build_and_filter(raw_companies, "indiamart.com", product, max_company_urls)


# =============================================================================
# TRADEINDIA HARVESTER
# =============================================================================

async def harvest_tradeindia(
    queries: list[str],
    product: str,
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    Tradeindia: try direct scraping first; fall back to indirect search if blocked.
    """
    logger.info(f"Starting Tradeindia harvest. product='{product}'")
    seen_urls: set[str] = set()
    raw_companies: list[dict] = []

    # Try direct scraping first (Tradeindia has lighter bot protection)
    async with httpx.AsyncClient(headers=_HEADERS, timeout=20.0, follow_redirects=True) as client:
        for i, query in enumerate(queries):
            if len(raw_companies) >= max_company_urls * 2:
                break
            if progress_callback:
                await progress_callback(int((i / len(queries)) * 80), f"Searching Tradeindia: '{query}'...")

            search_url = f"https://www.tradeindia.com/search/?search_query={urllib.parse.quote_plus(query)}"
            try:
                resp = await client.get(search_url)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "lxml")

                for card in soup.select("div.company-detail, div.product-listing, li.listing-item, div.listing-company"):
                    link = card.find("a", href=True)
                    if not link:
                        continue
                    url = link["href"]
                    if not url.startswith("http"):
                        url = "https://www.tradeindia.com" + url
                    if url in seen_urls or not _is_valid_tradeindia_company_url(url):
                        continue
                    seen_urls.add(url)
                    name = link.get_text(strip=True) or "Unknown"
                    snippet_tag = card.find("p") or card.find("span", class_=re.compile("desc|tag|detail"))
                    snippet = snippet_tag.get_text(strip=True)[:200] if snippet_tag else ""
                    raw_companies.append({"title": name, "url": url, "snippet": snippet})

            except Exception as e:
                logger.warning(f"Tradeindia direct scrape failed for '{query}': {e} — trying indirect search")
                # Indirect fallback
                site_query = f"site:tradeindia.com {query}"
                search_results = await _search_with_fallback(site_query, max_results=10)
                for r in search_results:
                    url = r.get("url", "")
                    if url and url not in seen_urls and _is_valid_tradeindia_company_url(url):
                        seen_urls.add(url)
                        raw_companies.append(r)

            await asyncio.sleep(random.uniform(1.5, 2.5))

    logger.info(f"Tradeindia: {len(raw_companies)} raw companies found")
    return await _build_and_filter(raw_companies, "tradeindia.com", product, max_company_urls)


# =============================================================================
# EXPORTERSINDIA HARVESTER
# =============================================================================

async def harvest_exportersindia(
    queries: list[str],
    product: str,
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """Direct httpx scraping — ExportersIndia has no significant bot protection."""
    logger.info(f"Harvesting ExportersIndia for product='{product}'")
    seen_urls: set[str] = set()
    raw_companies: list[dict] = []

    async with httpx.AsyncClient(headers=_HEADERS, timeout=20.0, follow_redirects=True) as client:
        for i, query in enumerate(queries):
            if len(raw_companies) >= max_company_urls * 2:
                break
            search_url = f"https://www.exportersindia.com/search.htm?keyword={urllib.parse.quote_plus(query)}"
            try:
                resp = await client.get(search_url)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "lxml")
                for card in soup.select("div.companyBox, div.supplier-listing, div.company-name"):
                    link = card.find("a", href=True)
                    if not link:
                        continue
                    url = link["href"]
                    if not url.startswith("http"):
                        url = "https://www.exportersindia.com" + url
                    if url in seen_urls or not _EXPORTERSINDIA_PATTERN.search(url):
                        continue
                    seen_urls.add(url)
                    name = link.get_text(strip=True)
                    raw_companies.append({"title": name, "url": url, "snippet": ""})
            except Exception as e:
                logger.warning(f"ExportersIndia scrape failed for '{query}': {e}")
                # Indirect fallback
                site_query = f"site:exportersindia.com {query}"
                search_results = await _search_with_fallback(site_query, max_results=10)
                for r in search_results:
                    url = r.get("url", "")
                    if url and url not in seen_urls and _EXPORTERSINDIA_PATTERN.search(url):
                        seen_urls.add(url)
                        raw_companies.append(r)
            await asyncio.sleep(random.uniform(1.5, 2.5))

    logger.info(f"ExportersIndia: {len(raw_companies)} raw companies found")
    return await _build_and_filter(raw_companies, "exportersindia.com", product, max_company_urls)


# =============================================================================
# JUSTDIAL HARVESTER
# =============================================================================

async def harvest_justdial(
    queries: list[str],
    product: str,
    location: str = "Coimbatore",
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    JustDial IS Cloudflare-protected. Uses indirect search with site:justdial.com.
    """
    logger.info(f"Harvesting JustDial (indirect) for product='{product}'")
    seen_urls: set[str] = set()
    raw_companies: list[dict] = []

    for i, query in enumerate(queries):
        if len(raw_companies) >= max_company_urls * 2:
            break
        full_query = f"site:justdial.com {query} {location}"
        results = await _search_with_fallback(full_query, max_results=10)
        await asyncio.sleep(random.uniform(1.0, 2.0))

        for r in results:
            url = r.get("url", "")
            if not url or not _JUSTDIAL_PATTERN.search(url):
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)
            raw_companies.append(r)

    logger.info(f"JustDial: {len(raw_companies)} raw companies found")
    return await _build_and_filter(raw_companies, "justdial.com", product, max_company_urls)


# =============================================================================
# SHARED BUILDER & PRE-FILTER
# =============================================================================

async def _build_and_filter(
    raw: list[dict],
    source_platform: str,
    product: str,
    max_results: int,
) -> list[HarvestedCompany]:
    """
    Convert raw search results to HarvestedCompany objects,
    run bulk pre-filter, sort by relevance, and cap at max_results.
    Only "low" verdicts are rejected — "medium" and "unknown" pass through
    so that companies with generic snippets get a fair chance at deep scraping.
    """
    if not raw:
        logger.warning(f"{source_platform}: No raw companies to filter — returning empty list")
        return []

    pairs = [(r.get("title", "Unknown"), r.get("snippet", "")) for r in raw]
    verdicts = await pre_filter_companies_bulk(pairs, product=product)

    companies: list[HarvestedCompany] = []
    for r, verdict in zip(raw, verdicts):
        if verdict == "low":
            logger.debug(f"Pre-filter rejected '{r.get('title', '?')}' as low relevance")
            continue
        companies.append(HarvestedCompany(
            name=r.get("title", "Unknown Company"),
            profile_url=r.get("url", ""),
            source_platform=source_platform,
            snippet=r.get("snippet", ""),
            location="",
            rating=None,
            initial_relevance=verdict,
        ))

    # Sort: high → medium → unknown
    order = {"high": 0, "medium": 1, "unknown": 2}
    companies.sort(key=lambda c: order.get(c.initial_relevance, 3))

    logger.info(
        f"{source_platform}: {len(companies)}/{len(raw)} companies passed pre-filter "
        f"(cap: {max_results})"
    )
    return companies[:max_results]
