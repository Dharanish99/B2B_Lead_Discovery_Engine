"""
forum_harvester.py — Harvests company mentions from forum platforms.

Supported platforms: Reddit, SkyscraperCity, generic forums

Forums don't have "company profile pages" — they have posts where companies
are DISCUSSED. Strategy:
  1. Search forum → find posts mentioning companies
  2. Extract company names from posts via LLM entity extraction
  3. Find each company's actual website URL via DuckDuckGo
  4. Return the company's real website as the profile_url for deep scraping

This is the INDIRECT path: Forum post → extract name → find website → scrape website.
"""
import asyncio
import json
import logging
import random
import urllib.parse
from typing import Callable, Optional

import httpx
from bs4 import BeautifulSoup
from openai import AsyncOpenAI

from app.config import settings
from app.core.platform_detector import HarvestedCompany

logger = logging.getLogger(__name__)

_groq_client = AsyncOpenAI(
    api_key=settings.GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
}

_COMPANY_EXTRACT_PROMPT = """Extract all real company names mentioned in the following forum post snippets.
Only include actual companies (not products, not generic terms).
Return a JSON array of strings. No explanation. No preamble.
If no companies are mentioned, return [].

Text:
{text}
"""


# =============================================================================
# LLM ENTITY EXTRACTION (batched — up to 5 snippets per call)
# =============================================================================

async def _extract_company_names_llm(snippets: list[str]) -> list[str]:
    """
    Extract company names from forum post snippets using Groq.
    Batches up to 5 snippets per API call to minimize token usage.
    """
    if not snippets or not settings.GROQ_API_KEY:
        return []

    combined = "\n\n---\n\n".join(snippets[:5])
    prompt = _COMPANY_EXTRACT_PROMPT.format(text=combined[:3000])

    try:
        response = await _groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=200,
        )
        raw = (response.choices[0].message.content or "").strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        names: list[str] = json.loads(raw)
        return [n.strip() for n in names if isinstance(n, str) and len(n.strip()) > 2]
    except Exception as e:
        logger.warning(f"Company name extraction failed: {e}")
        return []


# =============================================================================
# COMPANY WEBSITE FINDER
# =============================================================================

async def _find_company_website(company_name: str) -> Optional[str]:
    """
    Find a company's actual website URL by searching for their name.
    Uses the full SerpAPI → Google CSE → Brave → DDG fallback chain.
    Returns the first non-social-media result URL, or None.
    """
    from app.core.harvesters.directory_harvester import _search_with_fallback

    _blocked_domains = {
        "linkedin.com", "facebook.com", "twitter.com", "instagram.com",
        "youtube.com", "wikipedia.org", "reddit.com", "indiamart.com",
        "tradeindia.com", "justdial.com", "amazon.com", "flipkart.com",
    }

    query = f'"{company_name}" official site'
    results = await _search_with_fallback(query, max_results=5)

    for r in results:
        href = r.get("url", "")
        if not href.startswith("http"):
            continue
        domain = urllib.parse.urlparse(href).netloc.lower().removeprefix("www.")
        if not any(blocked in domain for blocked in _blocked_domains):
            return href

    return None


# =============================================================================
# MAIN FORUM HARVESTER
# =============================================================================

async def harvest_forum(
    platform_key: str,
    queries: list[str],
    product: str,
    search_url_template: str,
    max_company_urls: int = 20,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    Generic forum harvester. Works for Reddit, SkyscraperCity, and similar.

    Strategy:
    1. Search forum using provided search_url_template
    2. Parse post titles and snippets
    3. Extract company names via LLM (batched 5 snippets per call)
    4. Find each company's website via DuckDuckGo
    5. Return HarvestedCompany list with real website URLs
    """
    logger.info(f"Harvesting forum '{platform_key}' for product='{product}'")
    all_snippets: list[str] = []
    seen_names: set[str] = set()
    companies: list[HarvestedCompany] = []

    async with httpx.AsyncClient(headers=_HEADERS, timeout=15.0, follow_redirects=True) as client:
        for i, query in enumerate(queries):
            if len(companies) >= max_company_urls:
                break
            if progress_callback:
                await progress_callback(int((i / len(queries)) * 60), f"Searching {platform_key}: '{query}'...")

            # Build search URL from template
            search_url = search_url_template.replace("{query}", urllib.parse.quote_plus(query))

            try:
                resp = await client.get(search_url)
                soup = BeautifulSoup(resp.text, "lxml")

                # Collect post titles and snippets
                page_snippets: list[str] = []
                for el in soup.select(
                    "h3, h2, .search-result__title, .entry-title, "
                    "div.search-result__snippet, p.description, "
                    "div.post-content, li.search-result"
                )[:20]:
                    text = el.get_text(strip=True)
                    if len(text) > 20:
                        page_snippets.append(text[:300])

                if page_snippets:
                    all_snippets.extend(page_snippets)

            except Exception as e:
                logger.warning(f"Forum search failed for '{query}' on '{platform_key}': {e}")

            await asyncio.sleep(random.uniform(1.5, 3.0))

    # Process snippets in batches of 5
    for batch_start in range(0, len(all_snippets), 5):
        if len(companies) >= max_company_urls:
            break
        batch = all_snippets[batch_start:batch_start + 5]
        extracted_names = await _extract_company_names_llm(batch)

        for name in extracted_names:
            if len(companies) >= max_company_urls:
                break
            if name.lower() in seen_names:
                continue
            seen_names.add(name.lower())

            await asyncio.sleep(3.0)  # DDG rate limit
            website_url = await _find_company_website(name)

            if not website_url:
                logger.debug(f"No website found for forum-mentioned company '{name}' — skipping")
                continue

            companies.append(HarvestedCompany(
                name=name,
                profile_url=website_url,
                source_platform=platform_key,
                snippet=f"Mentioned in {platform_key} discussion about {product}",
                location="",
                rating=None,
                initial_relevance="medium",
            ))
            logger.info(f"Forum → Company found: '{name}' → {website_url}")

        await asyncio.sleep(0.5)

    logger.info(f"Forum '{platform_key}': {len(companies)} companies harvested")
    return companies
