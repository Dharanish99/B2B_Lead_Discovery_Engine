"""
pipeline.py — Orchestration layer for the Lead Discovery Engine.

Two execution modes:
  1. DIRECT MODE: URL is a company website → feeds directly into existing
     scraper → extractor → scorer pipeline (unchanged from v1).

  2. PLATFORM MODE: URL is a known platform (IndiaMART, Tradeindia, Maps, etc.)
     → generates AI search queries → harvests company URLs from platform
     → pre-filters with batched LLM → deep-scrapes each surviving company
     using the SAME existing scraper/extractor/scorer pipeline.

The existing scraper.py, extractor.py, and scorer.py are NOT modified.
All changes are in this orchestration layer only.
"""
import asyncio
import logging
import urllib.parse
from datetime import datetime, timezone
from typing import Callable, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.platform_detector import detect_platform, HarvestedCompany, PlatformDetectionResult
from app.core.query_builder import build_search_queries
from app.core.pre_filter import pre_filter_companies_bulk
from app.core.scraper import scrape_site
from app.core.extractor import extract_signals
from app.core.scorer import score_company
from app.database import AsyncSessionLocal
from app.models.job import ScrapeJob
from app.models.lead import Lead

logger = logging.getLogger(__name__)


# =============================================================================
# JOB STATE HELPERS
# =============================================================================

async def _update_job(job_uuid: UUID, **kwargs) -> None:
    """
    Safely update ScrapeJob fields in a new isolated DB session.
    Uses a fresh session to avoid closed-session errors in background tasks.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ScrapeJob).where(ScrapeJob.id == job_uuid))
        job = result.scalar_one_or_none()
        if not job:
            return
        for key, value in kwargs.items():
            if hasattr(job, key):
                setattr(job, key, value)
        await session.commit()


# =============================================================================
# DIRECT PIPELINE (existing flow — unchanged)
# =============================================================================

async def run_direct_pipeline(job_uuid: UUID, url: str, product: str) -> None:
    """
    Single-company direct scrape pipeline.
    Identical to the original v1 run_pipeline logic.
    Calls scrape_site → extract_signals → score_company → saves Lead.
    """
    async with AsyncSessionLocal() as session:
        try:
            logger.info(f"[DIRECT] Job {job_uuid} starting — URL: {url}")

            await _update_job(job_uuid, status="scraping", progress=10,
                              progress_message="Starting deep scraper...")

            # --- Phase 1: Scrape ---
            async def progress_callback(percent: int, message: str):
                scaled = 10 + int(percent * 0.35)  # Scale 0-100% into 10%-45% range
                await _update_job(job_uuid, progress=scaled, progress_message=message, status="scraping")

            scraped_site = await scrape_site(
                url=url,
                max_pages=settings.MAX_PAGES_PER_DOMAIN,
                progress_callback=progress_callback,
            )

            await _update_job(
                job_uuid,
                total_pages_scraped=len(scraped_site.pages),
                progress=45,
                progress_message=f"Scraped {len(scraped_site.pages)} pages. Extracting signals...",
                status="scraping",
            )
            logger.info(f"[DIRECT] Job {job_uuid} — {len(scraped_site.pages)} pages scraped")

            # --- Phase 2: Extract signals ---
            await _update_job(job_uuid, status="extracting", progress=50,
                              progress_message="Extracting signals...")
            signal_bundle = await extract_signals(scraped_site)
            logger.info(
                f"[DIRECT] Signals — company: '{signal_bundle.company_name}', "
                f"sector: '{signal_bundle.detected_sector}', "
                f"keyword_score: {signal_bundle.keyword_score:.1f}"
            )

            # --- Phase 3: AI Score ---
            await _update_job(job_uuid, status="scoring", progress=65,
                              progress_message="AI scoring with Llama 3.3 70B...")
            scoring_result = await score_company(signal_bundle)
            logger.info(
                f"[DIRECT] Score — {scoring_result.score:.1f}/10, "
                f"confidence={scoring_result.confidence}, model={scoring_result.model_used}"
            )

            # --- Phase 4: Persist Lead ---
            lead_pages = [p.url for p in scraped_site.pages]
            new_lead = Lead(
                job_id=job_uuid,
                company_name=signal_bundle.company_name,
                url=signal_bundle.root_url,
                domain=signal_bundle.domain,
                score=scoring_result.score,
                confidence=scoring_result.confidence,
                sector=scoring_result.sector,
                reasoning=scoring_result.reasoning,
                evidence=scoring_result.evidence,
                direct_cad_mention=scoring_result.direct_cad_mention,
                cad_tools_found=scoring_result.cad_tools_found,
                job_roles_found=scoring_result.job_roles_found,
                keyword_score=signal_bundle.keyword_score,
                contact_phone=signal_bundle.contact_phone,
                contact_email=signal_bundle.contact_email,
                contact_address=signal_bundle.contact_address,
                pages_scraped=lead_pages,
                source_platform="direct",
            )
            session.add(new_lead)
            await session.commit()

            # --- Done ---
            await _update_job(
                job_uuid,
                status="done", progress=100,
                progress_message="Analysis complete. Lead scored and saved.",
                completed_at=datetime.now(timezone.utc),
            )
            logger.info(f"[DIRECT] Job {job_uuid} completed successfully")

        except Exception as e:
            logger.exception(f"[DIRECT] Job {job_uuid} failed: {e}")
            await _fail_job(job_uuid, str(e))


# =============================================================================
# PLATFORM PIPELINE (new harvesting + multi-company flow)
# =============================================================================

async def run_platform_pipeline(
    job_uuid: UUID,
    url: str,
    product: str,
    location: str,
    max_results: int,
    detection: PlatformDetectionResult,
) -> None:
    """
    Platform-mode pipeline:
    Phase 0: Already detected (passed in)
    Phase 1: Build AI search queries
    Phase 2: Harvest company URLs from platform
    Phase 3: Bulk pre-filter
    Phase 4: Deep scrape + extract + score each (up to 3 concurrent)
    Phase 5: Mark job done
    """
    try:
        # --- Phase 1: Query generation ---
        await _update_job(job_uuid, status="searching", progress=8,
                          progress_message=f"Building AI search queries for {detection.platform_key}...")

        queries = await build_search_queries(
            product=product,
            platform_type=detection.platform_type,
            platform_name=detection.platform_key or "",
            geography=location,
            num_queries=5,
        )
        await _update_job(job_uuid, queries_used=queries)
        logger.info(f"[PLATFORM] Job {job_uuid} — {len(queries)} queries: {queries}")

        # --- Phase 2: Harvest ---
        await _update_job(job_uuid, status="harvesting", progress=15,
                          progress_message=f"Harvesting companies from {detection.platform_key}...")

        harvested = await dispatch_harvester(
            detection=detection,
            queries=queries,
            product=product,
            location=location,
            max_company_urls=max_results * 2,  # harvest 2x, pre-filter down
        )
        await _update_job(job_uuid, companies_harvested=len(harvested))
        logger.info(f"[PLATFORM] Job {job_uuid} — {len(harvested)} raw companies harvested")

        if not harvested:
            logger.warning(f"[PLATFORM] Job {job_uuid} — No companies harvested. Marking done with 0 leads.")
            await _update_job(
                job_uuid, status="done", progress=100,
                progress_message="No companies found on platform for these queries.",
                completed_at=datetime.now(timezone.utc),
            )
            return

        # --- Phase 3: Pre-filter (already done per-harvester, but apply global cap) ---
        await _update_job(job_uuid, status="filtering", progress=30,
                          progress_message=f"Pre-filtering {len(harvested)} candidates...")

        # Reject "low" and cap at max_results
        filtered = [c for c in harvested if c.initial_relevance != "low"][:max_results]
        rejected = len(harvested) - len(filtered)
        await _update_job(
            job_uuid, companies_pre_filtered_out=rejected,
            progress_message=f"Retained {len(filtered)} companies after pre-filter ({rejected} rejected)"
        )
        logger.info(f"[PLATFORM] Job {job_uuid} — {len(filtered)} companies after cap (rejected {rejected})")

        # --- Phase 4: Deep scrape + extract + score each company ---
        semaphore = asyncio.Semaphore(3)

        async def process_company(company: HarvestedCompany, index: int) -> None:
            async with semaphore:
                progress = 35 + int((index / max(len(filtered), 1)) * 55)
                await _update_job(
                    job_uuid, progress=progress,
                    progress_message=f"Scraping {company.name} ({index + 1}/{len(filtered)})...",
                    status="scraping",
                )
                try:
                    # Sub-progress suppressed to avoid noise
                    scraped = await scrape_site(
                        url=company.profile_url,
                        max_pages=settings.MAX_PAGES_PER_DOMAIN,
                        progress_callback=None,
                    )

                    signals = await extract_signals(scraped)

                    # Enrich with harvested metadata where extractor had nothing
                    if not signals.company_name or signals.company_name in ("Unknown Company", "Business Lead"):
                        signals.company_name = company.name
                    if not signals.contact_address and company.location:
                        signals.contact_address = company.location

                    score_result = await score_company(signals)

                    lead_pages = [p.url for p in scraped.pages]
                    async with AsyncSessionLocal() as lead_session:
                        new_lead = Lead(
                            job_id=job_uuid,
                            company_name=signals.company_name,
                            url=company.profile_url,
                            domain=urllib.parse.urlparse(company.profile_url).netloc.lower().removeprefix("www."),
                            score=score_result.score,
                            confidence=score_result.confidence,
                            sector=score_result.sector,
                            reasoning=score_result.reasoning,
                            evidence=score_result.evidence,
                            direct_cad_mention=score_result.direct_cad_mention,
                            cad_tools_found=score_result.cad_tools_found,
                            job_roles_found=score_result.job_roles_found,
                            keyword_score=signals.keyword_score,
                            contact_phone=signals.contact_phone,
                            contact_email=signals.contact_email,
                            contact_address=signals.contact_address,
                            pages_scraped=lead_pages,
                            source_platform=company.source_platform,
                        )
                        lead_session.add(new_lead)
                        await lead_session.commit()

                    logger.info(
                        f"[PLATFORM] Scored '{signals.company_name}': "
                        f"{score_result.score:.1f}/10 ({score_result.confidence})"
                    )

                except Exception as e:
                    logger.error(f"[PLATFORM] Failed to process '{company.name}' ({company.profile_url}): {e}")

        tasks = [process_company(c, i) for i, c in enumerate(filtered)]
        await asyncio.gather(*tasks)

        # --- Phase 5: Done ---
        await _update_job(
            job_uuid,
            status="done", progress=100,
            progress_message=f"Complete. {len(filtered)} companies analysed.",
            completed_at=datetime.now(timezone.utc),
        )
        logger.info(f"[PLATFORM] Job {job_uuid} completed — {len(filtered)} companies processed")

    except Exception as e:
        logger.exception(f"[PLATFORM] Job {job_uuid} failed: {e}")
        await _fail_job(job_uuid, str(e))


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

async def run_pipeline(
    job_id: str,
    url: str,
    product: str,
    location: str,
    max_results: int,
    db: AsyncSession,
) -> None:
    """
    Top-level pipeline entry point. Called by the jobs endpoint as a background task.

    Phase 0: Detect if URL is a platform or direct company site.
    Then routes to either run_direct_pipeline or run_platform_pipeline.
    """
    job_uuid = UUID(job_id) if isinstance(job_id, str) else job_id

    try:
        # Phase 0: Platform detection
        await _update_job(job_uuid, status="detecting", progress=3,
                          progress_message="Analysing submitted URL...")

        detection = detect_platform(url)

        # Record detection result in job
        await _update_job(
            job_uuid,
            input_mode="platform_search" if detection.is_platform else "direct",
            platform_key=detection.platform_key,
            platform_type=detection.platform_type,
        )

        if not detection.is_platform:
            # DIRECT MODE
            logger.info(f"Job {job_uuid} → DIRECT mode (URL: {url})")
            await run_direct_pipeline(job_uuid, url, product)
        else:
            # PLATFORM MODE
            logger.info(f"Job {job_uuid} → PLATFORM mode (platform: {detection.platform_key})")
            await run_platform_pipeline(
                job_uuid=job_uuid,
                url=url,
                product=product,
                location=location,
                max_results=max_results,
                detection=detection,
            )

    except Exception as e:
        logger.exception(f"Job {job_uuid} top-level failure: {e}")
        await _fail_job(job_uuid, str(e))


# =============================================================================
# HARVESTER DISPATCH ROUTER
# =============================================================================

async def dispatch_harvester(
    detection: PlatformDetectionResult,
    queries: list[str],
    product: str,
    location: str,
    max_company_urls: int,
) -> list[HarvestedCompany]:
    """
    Routes to the correct harvester based on platform_type and platform_key.
    Returns [] (never raises) if the platform has no harvester implementation.
    """
    from app.core.harvesters.directory_harvester import (
        harvest_indiamart, harvest_tradeindia,
        harvest_exportersindia, harvest_justdial,
    )
    from app.core.harvesters.forum_harvester import harvest_forum
    from app.core.harvesters.maps_harvester import harvest_google_maps
    from app.core.harvesters.startup_harvester import harvest_tracxn, harvest_crunchbase

    key = detection.platform_key or ""
    ptype = detection.platform_type

    try:
        if key == "indiamart.com":
            return await harvest_indiamart(queries, product, max_company_urls)
        elif key == "tradeindia.com":
            return await harvest_tradeindia(queries, product, max_company_urls)
        elif key == "exportersindia.com":
            return await harvest_exportersindia(queries, product, max_company_urls)
        elif key == "justdial.com":
            return await harvest_justdial(queries, product, location, max_company_urls)
        elif ptype == "forum":
            config = detection.config
            return await harvest_forum(
                platform_key=key,
                queries=queries,
                product=product,
                search_url_template=config.get("search_url_template", ""),
                max_company_urls=max_company_urls,
            )
        elif ptype == "maps":
            return await harvest_google_maps(queries, product, location, max_company_urls)
        elif key == "tracxn.com":
            return await harvest_tracxn(queries, product, max_company_urls)
        elif key == "crunchbase.com":
            return await harvest_crunchbase(queries, product, max_company_urls)
        elif key == "linkedin.com" or ptype == "professional_network":
            return await harvest_linkedin_indirect(queries, product, location, max_company_urls)
        else:
            logger.warning(f"No harvester for platform '{key}' (type: '{ptype}') — falling back to direct scrape of: {detection.original_url}")
            return []
    except Exception as e:
        logger.error(f"Harvester dispatch failed for '{key}': {e}")
        return []


# =============================================================================
# LINKEDIN INDIRECT HARVESTER (in pipeline to avoid circular imports)
# =============================================================================

async def harvest_linkedin_indirect(
    queries: list[str],
    product: str,
    location: str,
    max_company_urls: int,
    progress_callback: Optional[Callable] = None,
) -> list[HarvestedCompany]:
    """
    LinkedIn blocks all direct scraping. Indirect approach:
    1. Google CSE with site:linkedin.com/company {query} {location}
    2. Parse LinkedIn company page URLs from results
    3. For each URL: try to extract company website via Google search of company name
    """
    import re
    from app.core.harvesters.directory_harvester import _search_with_fallback
    from app.core.harvesters.forum_harvester import _find_company_website

    _LI_PATTERN = re.compile(r"linkedin\.com/company/[\w\-]+", re.IGNORECASE)
    seen_companies: set[str] = set()
    companies: list[HarvestedCompany] = []

    for i, query in enumerate(queries):
        if len(companies) >= max_company_urls:
            break
        full_query = f"site:linkedin.com/company {query} {location}"
        results = await _search_with_fallback(full_query, max_results=10)
        await asyncio.sleep(1.5)

        for r in results:
            url = r.get("url", "")
            if not url or not _LI_PATTERN.search(url):
                continue
            # Extract company slug as name
            slug = url.rstrip("/").split("/")[-1].replace("-", " ").title()
            if slug.lower() in seen_companies:
                continue
            seen_companies.add(slug.lower())

            name = r.get("title", slug).split(" | ")[0].split(" - ")[0].strip()
            await asyncio.sleep(3.0)
            website = await _find_company_website(name)
            if not website:
                continue

            companies.append(HarvestedCompany(
                name=name,
                profile_url=website,
                source_platform="linkedin.com",
                snippet=r.get("snippet", ""),
                location=location,
                initial_relevance="unknown",
            ))

    logger.info(f"LinkedIn indirect: {len(companies)} companies found")
    return companies[:max_company_urls]


# =============================================================================
# FAILURE HELPER
# =============================================================================

async def _fail_job(job_uuid: UUID, error_message: str) -> None:
    """Record a job failure safely."""
    try:
        await _update_job(
            job_uuid,
            status="failed",
            progress_message="Job failed during processing.",
            error_message=error_message,
            completed_at=datetime.now(timezone.utc),
        )
    except Exception as e:
        logger.error(f"Failed to record failure for job {job_uuid}: {e}")
