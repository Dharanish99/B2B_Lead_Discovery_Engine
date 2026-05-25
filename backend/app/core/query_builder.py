"""
query_builder.py — AI-powered, platform-aware search query generator.

Uses Groq to generate optimised search queries for a given product + platform
combination. Results are cached in-memory to avoid redundant API calls within
the same process lifetime.
"""
import json
import logging
import urllib.parse
from typing import Optional

from openai import AsyncOpenAI
from app.config import settings

logger = logging.getLogger(__name__)

# =============================================================================
# GROQ CLIENT (OpenAI-compatible)
# =============================================================================

_groq_client = AsyncOpenAI(
    api_key=settings.GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
)

# In-memory query cache: keyed by "{product}::{platform_type}::{platform_name}"
_query_cache: dict[str, list[str]] = {}

# =============================================================================
# PROMPT TEMPLATE
# =============================================================================

QUERY_BUILD_PROMPT = """You are a B2B sales intelligence expert. Your task is to generate precise, \
platform-optimised search queries to find companies that BUY, USE, or would \
BENEFIT FROM purchasing: {product}

Platform type: {platform_type}
Platform name: {platform_name}
Target geography: {geography}

Generate {num_queries} search queries optimised for this platform. Each query \
should approach the target product from a different angle:

Angle 1 — Direct: companies that explicitly mention the product by name
Angle 2 — Sector: companies in industries that always use this product
Angle 3 — Job role: companies hiring people who use this product
Angle 4 — Workflow: companies doing work that requires this product
Angle 5 — Competitor: companies using competing products who could switch

For platform type "b2b_directory": use short 2-4 word product/sector queries.
  Example for SolidWorks: ["solidworks cad", "mechanical design engineering", \
"sheet metal fabrication", "injection moulding manufacturer", "cad designer hiring"]

For platform type "forum": use question/discussion-style queries.
  Example: ["solidworks recommendation", "cad software engineering", \
"which cad tool manufacturing", "design engineer software choice"]

For platform type "maps": use business type queries with location.
  Example: ["mechanical engineering firm", "precision manufacturing", \
"product design studio", "tool and die maker"]

For platform type "startup_database": use tech/product category terms.
  Example: ["manufacturing software", "CAD integration", "engineering tools", \
"product lifecycle management"]

For platform type "professional_network": use job title and skill terms.
  Example: ["mechanical design engineer", "solidworks designer", \
"cad technician", "product development engineer"]

Return ONLY a valid JSON array of strings. No explanation. No preamble. No markdown fences.
Example: ["query one", "query two", "query three"]
"""

# Hardcoded fallback queries if LLM fails — generic enough to always work
_FALLBACK_QUERIES: dict[str, list[str]] = {
    "b2b_directory": [
        "solidworks cad", "mechanical design engineering",
        "sheet metal fabrication", "injection moulding manufacturer",
    ],
    "forum": [
        "solidworks recommendation manufacturing",
        "cad software mechanical engineering",
        "which cad tool design firm",
    ],
    "maps": [
        "mechanical engineering firm",
        "precision manufacturing company",
        "product design studio",
    ],
    "startup_database": [
        "manufacturing engineering software",
        "CAD product design",
        "mechanical product development",
    ],
    "professional_network": [
        "mechanical design engineer solidworks",
        "cad designer manufacturing",
        "product development engineer",
    ],
    "default": [
        "mechanical design engineering",
        "precision manufacturing",
        "cad engineering firm",
    ],
}


# =============================================================================
# MAIN QUERY BUILDER
# =============================================================================

async def build_search_queries(
    product: str,
    platform_type: str,
    platform_name: str,
    geography: str = "India",
    num_queries: int = 5,
) -> list[str]:
    """
    Use Groq llama-3.3-70b-versatile to generate platform-specific search queries.

    - Results are cached in-memory keyed by product+platform_type+platform_name
    - On any failure (API error, parse error), gracefully returns a hardcoded fallback list
    - temperature=0.3: slight creativity for query variety without going off-topic
    """
    cache_key = f"{product}::{platform_type}::{platform_name}"
    if cache_key in _query_cache:
        logger.info(f"Returning cached queries for '{cache_key}'")
        return _query_cache[cache_key]

    if not settings.GROQ_API_KEY:
        logger.warning("GROQ_API_KEY not set — returning fallback queries")
        return _get_fallback(platform_type)

    prompt = QUERY_BUILD_PROMPT.format(
        product=product,
        platform_type=platform_type,
        platform_name=platform_name,
        geography=geography,
        num_queries=num_queries,
    )

    try:
        response = await _groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=300,
        )
        raw = response.choices[0].message.content or ""
        raw = raw.strip()

        # Strip markdown fences if model wraps output in ```json ... ```
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        queries: list[str] = json.loads(raw)
        if not isinstance(queries, list) or not queries:
            raise ValueError("Parsed result is not a non-empty list")

        # Ensure all items are strings
        queries = [str(q).strip() for q in queries if str(q).strip()]
        logger.info(f"Generated {len(queries)} queries for '{product}' on '{platform_name}': {queries}")

        _query_cache[cache_key] = queries
        return queries

    except Exception as e:
        logger.warning(f"Query generation failed ({e}) — using hardcoded fallback for '{platform_type}'")
        return _get_fallback(platform_type)


def _get_fallback(platform_type: str) -> list[str]:
    return _FALLBACK_QUERIES.get(platform_type, _FALLBACK_QUERIES["default"])


# =============================================================================
# URL BUILDER HELPERS
# =============================================================================

def build_indiamart_url(query: str, location: str = "coimbatore") -> str:
    """Build IndiaMART search URL with encoded query and location."""
    encoded = urllib.parse.quote_plus(query)
    return f"https://www.indiamart.com/search.mp?ss={encoded}&location={urllib.parse.quote_plus(location)}"


def build_tradeindia_url(query: str) -> str:
    """Build Tradeindia search URL."""
    encoded = urllib.parse.quote_plus(query)
    return f"https://www.tradeindia.com/search/?search_query={encoded}"


def build_justdial_url(query: str, location: str = "coimbatore") -> str:
    """
    Build JustDial search URL.
    Format: https://www.justdial.com/{Location}/{encoded-query}
    - Location is capitalized
    - Query spaces become dashes
    """
    loc_cap = location.capitalize()
    encoded_query = query.replace(" ", "-")
    return f"https://www.justdial.com/{loc_cap}/{encoded_query}"


def build_google_cse_url(query: str, site: Optional[str] = None) -> str:
    """
    Build Google Custom Search API URL.
    If site is provided, prepends 'site:{site} ' to the query.
    Returns the full URL string (caller is responsible for making the HTTP request).
    """
    full_query = f"site:{site} {query}" if site else query
    params = urllib.parse.urlencode({
        "key": settings.GOOGLE_CSE_KEY,
        "cx": settings.GOOGLE_CSE_ID,
        "q": full_query,
        "num": 10,
    })
    return f"https://customsearch.googleapis.com/customsearch/v1?{params}"
