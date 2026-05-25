"""
platform_detector.py — URL classification layer for the Lead Discovery Engine.

Detects whether a submitted URL belongs to a known B2B platform (IndiaMART,
Tradeindia, Google Maps, etc.) or is a direct company website.

EXTENDING THE REGISTRY:
  To add a new platform, simply add an entry to PLATFORM_REGISTRY below.
  No other code changes are required — the pipeline will automatically route
  to the correct harvester based on the "handler" key.
"""
import logging
import urllib.parse
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# =============================================================================
# PLATFORM REGISTRY
# Maps domain strings (without www.) to handler configuration dicts.
# Adding a new platform requires only a new entry here.
# =============================================================================

PLATFORM_REGISTRY: dict[str, dict] = {
    "indiamart.com": {
        "type": "b2b_directory",
        "handler": "harvest_indiamart",
        "requires_playwright": False,   # Uses Google CSE indirect approach
        "anti_bot": "cloudflare",
        "search_url_template": "https://www.indiamart.com/search.mp?ss={query}",
        "company_url_pattern": r"indiamart\.com/[a-z0-9\-]+/?$",
        "pagination": True,
        "max_pages": 3,
    },
    "justdial.com": {
        "type": "b2b_directory",
        "handler": "harvest_justdial",
        "requires_playwright": False,   # Uses Google CSE indirect approach
        "anti_bot": "cloudflare",
        "search_url_template": "https://www.justdial.com/{location}/{query}",
        "company_url_pattern": r"justdial\.com/.+/[A-Z0-9\-]+",
        "pagination": True,
        "max_pages": 2,
    },
    "maps.google.com": {
        "type": "maps",
        "handler": "harvest_google_maps",
        "requires_playwright": False,
        "anti_bot": "none",
        "enabled": False,                              # Disabled — no API key configured
        "disabled_reason": "Google Maps API key not configured",
        "search_url_template": None,
        "company_url_pattern": None,
        "pagination": False,
        "max_pages": 0,
    },
    "google.com": {
        # Handles google.com/maps URLs
        "type": "maps",
        "handler": "harvest_google_maps",
        "requires_playwright": False,
        "anti_bot": "none",
        "enabled": False,                              # Disabled — no API key configured
        "disabled_reason": "Google Maps API key not configured",
        "search_url_template": None,
        "company_url_pattern": None,
        "pagination": False,
        "max_pages": 0,
    },
    "tracxn.com": {
        "type": "startup_database",
        "handler": "harvest_tracxn",
        "requires_playwright": True,
        "anti_bot": "light",
        "search_url_template": "https://tracxn.com/explore/companies?q={query}",
        "company_url_pattern": r"tracxn\.com/a/companies/.+",
        "pagination": True,
        "max_pages": 2,
    },
    "skyscrapercity.com": {
        "type": "forum",
        "handler": "harvest_forum",
        "requires_playwright": False,
        "anti_bot": "none",
        "search_url_template": "https://www.skyscrapercity.com/search/?q={query}&type=post",
        "company_url_pattern": None,
        "pagination": True,
        "max_pages": 3,
    },
    "reddit.com": {
        "type": "forum",
        "handler": "harvest_forum",
        "requires_playwright": False,
        "anti_bot": "none",
        "search_url_template": "https://www.reddit.com/search/?q={query}&type=link",
        "company_url_pattern": None,
        "pagination": False,
        "max_pages": 1,
    },
    "linkedin.com": {
        "type": "professional_network",
        "handler": "harvest_linkedin_indirect",
        "requires_playwright": False,   # Uses Google CSE indirect approach
        "anti_bot": "heavy",
        "search_url_template": None,
        "company_url_pattern": r"linkedin\.com/company/.+",
        "pagination": False,
        "max_pages": 1,
    },
    "crunchbase.com": {
        "type": "startup_database",
        "handler": "harvest_crunchbase",
        "requires_playwright": True,
        "anti_bot": "light",
        "search_url_template": "https://www.crunchbase.com/discover/organization.companies?q={query}",
        "company_url_pattern": r"crunchbase\.com/organization/.+",
        "pagination": True,
        "max_pages": 2,
    },
    "tradeindia.com": {
        "type": "b2b_directory",
        "handler": "harvest_tradeindia",
        "requires_playwright": False,
        "anti_bot": "none",
        "search_url_template": "https://www.tradeindia.com/search/?search_query={query}",
        "company_url_pattern": r"tradeindia\.com/[a-z0-9\-]+/",
        "pagination": True,
        "max_pages": 3,
    },
    "exportersindia.com": {
        "type": "b2b_directory",
        "handler": "harvest_exportersindia",
        "requires_playwright": False,
        "anti_bot": "none",
        "search_url_template": "https://www.exportersindia.com/search.htm?keyword={query}",
        "company_url_pattern": r"exportersindia\.com/[a-z0-9\-]+/",
        "pagination": True,
        "max_pages": 2,
    },
}


# =============================================================================
# DATACLASSES
# =============================================================================

@dataclass
class PlatformDetectionResult:
    """Result of classifying a submitted URL."""
    is_platform: bool           # True if URL matches a known platform
    platform_key: Optional[str] # e.g. "indiamart.com"; None for direct company URLs
    platform_type: str          # "b2b_directory" | "forum" | "maps" | "startup_database"
                                # | "professional_network" | "company" | "unknown"
    handler: Optional[str]      # function name to dispatch to, or None
    original_url: str           # the raw URL the user submitted
    detected_domain: str        # the extracted domain (without www.)
    config: dict                # the full PLATFORM_REGISTRY entry, or {}


@dataclass
class HarvestedCompany:
    """A single company discovered from a platform search."""
    name: str                   # company name extracted from listing
    profile_url: str            # the individual company page URL to deep-scrape
    source_platform: str        # which platform it came from, e.g. "indiamart.com"
    snippet: str = ""           # brief description or tagline from listing card
    location: str = ""          # city/region if available
    rating: Optional[float] = None  # star rating if available (e.g. from Maps)
    initial_relevance: str = "unknown"  # "high" | "medium" | "low" | "unknown" — pre-AI first pass


# =============================================================================
# DETECTION FUNCTION
# =============================================================================

def detect_platform(url: str) -> PlatformDetectionResult:
    """
    Parse the domain from the URL and check it against PLATFORM_REGISTRY.

    Matching logic:
    - Strips www. prefix before matching
    - Checks for exact domain match AND subdomain match (e.g. maps.google.com)
    - For google.com with /maps path, routes to Maps handler

    Returns:
    - PlatformDetectionResult with is_platform=True if matched
    - PlatformDetectionResult with is_platform=False, platform_type="company" if unmatched
      (direct company URL → goes straight to existing scraper pipeline)
    """
    try:
        parsed = urllib.parse.urlparse(url)
        raw_domain = parsed.netloc.lower()

        # Strip www. prefix
        domain = raw_domain.removeprefix("www.")

        def _disabled_result(detected_domain: str) -> PlatformDetectionResult:
            """Return a 'not a platform' result for explicitly disabled platforms."""
            return PlatformDetectionResult(
                is_platform=False,
                platform_key=None,
                platform_type="disabled",
                handler=None,
                original_url=url,
                detected_domain=detected_domain,
                config={},
            )

        # Check full domain first (e.g. "maps.google.com")
        if domain in PLATFORM_REGISTRY:
            config = PLATFORM_REGISTRY[domain]
            # Disabled platforms are treated as unknown — will not attempt harvesting
            if config.get("enabled", True) is False:
                logger.info(
                    f"Platform '{domain}' is disabled: {config.get('disabled_reason', 'no reason given')}. "
                    "Returning as disabled platform."
                )
                return PlatformDetectionResult(
                    is_platform=False,
                    platform_key=domain,
                    platform_type="disabled",
                    handler=None,
                    original_url=url,
                    detected_domain=domain,
                    config=config,
                )
            logger.info(f"Platform detected: '{domain}' → type='{config['type']}', handler='{config['handler']}'")
            return PlatformDetectionResult(
                is_platform=True,
                platform_key=domain,
                platform_type=config["type"],
                handler=config["handler"],
                original_url=url,
                detected_domain=domain,
                config=config,
            )

        # Special case: google.com with /maps in path
        if domain == "google.com" and "/maps" in parsed.path:
            config = PLATFORM_REGISTRY["maps.google.com"]
            if config.get("enabled", True) is False:
                logger.info("Google Maps URL detected but Maps harvester is disabled.")
                return PlatformDetectionResult(
                    is_platform=False,
                    platform_key="maps.google.com",
                    platform_type="disabled",
                    handler=None,
                    original_url=url,
                    detected_domain="maps.google.com",
                    config=config,
                )
            logger.info("Google Maps URL detected via path check")
            return PlatformDetectionResult(
                is_platform=True,
                platform_key="maps.google.com",
                platform_type="maps",
                handler="harvest_google_maps",
                original_url=url,
                detected_domain="maps.google.com",
                config=config,
            )

        # Check if domain ends with a known platform key (handles subdomains)
        for key, config in PLATFORM_REGISTRY.items():
            if domain.endswith("." + key) or domain == key:
                if config.get("enabled", True) is False:
                    logger.info(f"Platform '{key}' is disabled — treating as unknown.")
                    return _disabled_result(domain)
                logger.info(f"Platform detected via subdomain: '{domain}' → '{key}'")
                return PlatformDetectionResult(
                    is_platform=True,
                    platform_key=key,
                    platform_type=config["type"],
                    handler=config["handler"],
                    original_url=url,
                    detected_domain=domain,
                    config=config,
                )

        # No match — this is a direct company URL
        logger.info(f"No platform match for '{domain}' — treating as direct company URL")
        return PlatformDetectionResult(
            is_platform=False,
            platform_key=None,
            platform_type="company",
            handler=None,
            original_url=url,
            detected_domain=domain,
            config={},
        )

    except Exception as e:
        logger.error(f"Error during platform detection for '{url}': {e}")
        return PlatformDetectionResult(
            is_platform=False,
            platform_key=None,
            platform_type="unknown",
            handler=None,
            original_url=url,
            detected_domain="",
            config={},
        )
