"""
pre_filter.py — Fast two-stage company relevance pre-filter.

Before spending time deep-scraping a company, this module runs a quick
relevance check to decide if the company is worth processing at all.

Stage 1: Instant keyword check (no API, < 1ms)
Stage 2: Batched LLM check (10 companies per single Groq API call)

This keeps token usage within free-tier limits by never calling Groq
once per company — always batched.
"""
import asyncio
import logging
from typing import Optional

from openai import AsyncOpenAI
from app.config import settings

logger = logging.getLogger(__name__)

_groq_client = AsyncOpenAI(
    api_key=settings.GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
)

# =============================================================================
# KEYWORD SIGNAL SETS FOR STAGE 1 (instant, no API)
# =============================================================================

HIGH_INDICATORS: frozenset[str] = frozenset([
    "engineering", "manufacturer", "manufacturing", "fabrication", "machining",
    "design", "cad", "cnc", "precision", "aerospace", "automotive",
    "injection mould", "injection mold", "sheet metal", "solidworks", "catia",
    "autocad", "creo", "siemens nx", "3d printing", "additive manufacturing",
    "tooling", "jig", "fixture", "die casting", "forging", "stamping",
    "pump manufacturer", "valve manufacturer", "gear manufacturer",
    "hydraulic", "pneumatic", "robotics", "industrial automation",
    "product design", "r&d", "research and development", "prototype",
])

LOW_INDICATORS: frozenset[str] = frozenset([
    "restaurant", "hotel", "school", "college", "hospital", "pharmacy",
    "real estate", "textile trading", "garments", "grocery", "supermarket",
    "mobile repair", "beauty", "salon", "spa", "fashion", "boutique",
    "catering", "event management", "travel agency", "insurance agent",
    "financial advisor", "chartered accountant", "legal services",
    "astrology", "fitness", "yoga", "ayurveda",
])


# =============================================================================
# BATCH LLM PRE-FILTER
# =============================================================================

_BATCH_PROMPT_TEMPLATE = """You are a B2B sales qualification expert for {product}.

For each company below, reply with HIGH, MEDIUM, or LOW indicating whether 
that company would likely buy or use {product}.

{product} is used by mechanical engineers, product designers, and manufacturers
of physical engineered products (not software companies, not service firms).

Answer ONLY with a numbered list matching the input order. 
Format exactly: "1. HIGH" or "2. MEDIUM" or "3. LOW"
No explanations.

Companies:
{companies_block}
"""


async def pre_filter_batch(
    companies: list[tuple[str, str]],  # list of (company_name, snippet) tuples
    product: str = "SolidWorks CAD software",
) -> list[str]:
    """
    Send a batch of up to PRE_FILTER_BATCH_SIZE companies to Groq in ONE call.
    Returns a list of verdicts: "high" | "medium" | "low" | "unknown"
    The returned list is the same length as the input list.
    """
    if not companies:
        return []

    if not settings.GROQ_API_KEY:
        logger.warning("GROQ_API_KEY not set — all companies default to 'unknown' in pre-filter")
        return ["unknown"] * len(companies)

    # Build the numbered company block for the prompt
    lines = []
    for i, (name, snippet) in enumerate(companies, start=1):
        desc = snippet[:200] if snippet else "No description available"
        lines.append(f"{i}. Company: {name}\n   Description: {desc}")
    companies_block = "\n\n".join(lines)

    prompt = _BATCH_PROMPT_TEMPLATE.format(
        product=product,
        companies_block=companies_block,
    )

    try:
        response = await _groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",  # Fast, cheap model for pre-filtering
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=len(companies) * 10 + 50,
        )
        raw = (response.choices[0].message.content or "").strip()

        # Parse numbered verdicts
        verdicts: list[str] = []
        raw_lines = [l.strip() for l in raw.splitlines() if l.strip()]
        for line in raw_lines:
            lower = line.lower()
            if "high" in lower:
                verdicts.append("high")
            elif "medium" in lower:
                verdicts.append("medium")
            elif "low" in lower:
                verdicts.append("low")

        # Pad or trim to match input length
        while len(verdicts) < len(companies):
            verdicts.append("unknown")
        verdicts = verdicts[: len(companies)]

        logger.info(f"Pre-filter batch of {len(companies)}: {dict(zip([c[0] for c in companies], verdicts))}")
        return verdicts

    except Exception as e:
        logger.warning(f"LLM pre-filter batch failed ({e}) — defaulting to 'unknown' for all")
        return ["unknown"] * len(companies)


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

async def pre_filter_company(
    company_name: str,
    snippet: str,
    platform_type: str,
    product: str = "SolidWorks CAD software",
) -> str:
    """
    Two-stage relevance filter for a single company.

    Order of evaluation:
    1. LOW indicator match → explicit rejection (e.g. "restaurant", "salon")
    2. HIGH indicator match → fast accept (e.g. "machining", "solidworks")
    3. Short/generic snippet (< 30 chars) → default to 'medium'
       (platform listing pages often have no meaningful snippet)
    4. Stage 2 LLM → only for companies with real but ambiguous snippets
       (should be called via pre_filter_companies_bulk for efficiency)

    NEVER returns 'low' unless there is a positive LOW-indicator keyword hit.
    An empty or generic snippet is NOT grounds for rejection.

    Returns: "high" | "medium" | "low"
    """
    text = (company_name + " " + snippet).lower()

    # Stage 1a — Explicit LOW signals (positive rejection only)
    for indicator in LOW_INDICATORS:
        if indicator in text:
            logger.debug(f"Pre-filter Stage 1 LOW: '{company_name}' (matched '{indicator}')")
            return "low"

    # Stage 1b — Explicit HIGH signals (fast accept)
    for indicator in HIGH_INDICATORS:
        if indicator in text:
            logger.debug(f"Pre-filter Stage 1 HIGH: '{company_name}' (matched '{indicator}')")
            return "high"

    # Stage 1c — Generic or missing snippet
    # Don't call LLM for single companies — let bulk pre_filter_companies_bulk handle
    # batching. Return medium as the safe default to pass through to deep scraping.
    if len(snippet.strip()) < 30:
        logger.debug(f"Pre-filter MEDIUM (no/short snippet): '{company_name}'")
        return "medium"

    # Stage 2 — Single-item LLM batch (prefer to call pre_filter_companies_bulk instead)
    results = await pre_filter_batch([(company_name, snippet)], product=product)
    verdict = results[0] if results else "medium"
    # Even if LLM is inconclusive, default to 'medium' not 'low'
    return verdict if verdict in ("high", "low", "medium") else "medium"


async def pre_filter_companies_bulk(
    companies: list[tuple[str, str]],  # list of (name, snippet)
    product: str = "SolidWorks CAD software",
    batch_size: Optional[int] = None,
) -> list[str]:
    """
    Efficiently pre-filter a large list of companies.

    Stage 1: Instant keyword check for all companies.
      - LOW-indicator hit → 'low' (explicit rejection)
      - HIGH-indicator hit → 'high' (fast accept)
      - Short/generic snippet (< 30 chars) → 'medium' (safe pass-through)
        Platform listing pages often return generic snippets like
        "IndiaMART — B2B marketplace" which have no product signals.
        We must NOT reject these — the deep scraper will find real evidence.
      - Ambiguous (long snippet, no keyword) → Stage 2 LLM batch

    Stage 2: Batched LLM calls (10 companies per Groq call) only for
    companies with real snippets that didn't hit any keyword.

    Returns a list of verdicts in the same order as input.
    NEVER returns 'unknown' — unknown/inconclusive always resolves to 'medium'.
    """
    if batch_size is None:
        batch_size = settings.PRE_FILTER_BATCH_SIZE

    verdicts: list[str] = ["medium"] * len(companies)  # safe default
    stage2_indices: list[int] = []

    # Stage 1 pass
    for i, (name, snippet) in enumerate(companies):
        combined = (name + " " + snippet).lower()
        matched_low = any(ind in combined for ind in LOW_INDICATORS)
        matched_high = any(ind in combined for ind in HIGH_INDICATORS)

        if matched_low:
            verdicts[i] = "low"
        elif matched_high:
            verdicts[i] = "high"
        elif len(snippet.strip()) < 30:
            # Generic/missing snippet — pass to deep scraper as 'medium'
            verdicts[i] = "medium"
        else:
            # Long snippet with no keyword hit — needs LLM judgment
            stage2_indices.append(i)

    logger.info(
        f"Pre-filter Stage 1: {len(companies)} companies → "
        f"{verdicts.count('high')} high, {verdicts.count('low')} low, "
        f"{verdicts.count('medium')} medium (early), "
        f"{len(stage2_indices)} going to LLM"
    )

    # Stage 2 — batch LLM for companies with real ambiguous snippets
    if stage2_indices:
        batch_companies = [(companies[i][0], companies[i][1]) for i in stage2_indices]
        batches = [batch_companies[j:j + batch_size] for j in range(0, len(batch_companies), batch_size)]

        all_stage2_verdicts: list[str] = []
        for batch in batches:
            batch_results = await pre_filter_batch(batch, product=product)
            all_stage2_verdicts.extend(batch_results)
            await asyncio.sleep(0.5)

        for i, original_idx in enumerate(stage2_indices):
            if i < len(all_stage2_verdicts):
                # LLM result: accept high/medium/low; anything else defaults to 'medium'
                llm_verdict = all_stage2_verdicts[i]
                verdicts[original_idx] = llm_verdict if llm_verdict in ("high", "medium", "low") else "medium"

    logger.info(
        f"Pre-filter complete: {verdicts.count('high')} high, "
        f"{verdicts.count('medium')} medium, {verdicts.count('low')} low"
    )
    return verdicts
