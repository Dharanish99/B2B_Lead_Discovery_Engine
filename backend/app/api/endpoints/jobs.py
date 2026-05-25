import asyncio
import io
import json
import logging
from uuid import UUID
from typing import List, Optional
from urllib.parse import urlparse, urlencode, urlunparse, parse_qs

import httpx
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse, Response
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.job import ScrapeJob
from app.models.lead import Lead
from app.schemas.job import JobCreate, JobResponse, JobDetailResponse, JobSummary, PlatformDetectResponse
from app.schemas.lead import LeadResponse
from app.core.exceptions import JobNotFoundException, InvalidURLException
from app.core.pipeline import run_pipeline
from app.core.platform_detector import detect_platform

logger = logging.getLogger(__name__)

router = APIRouter()

# Tracking/referral parameters that are never needed for scraping and
# commonly cause URL validation failures (e.g. Google's ?srsltid= token).
_TRACKING_PARAMS = frozenset({
    "srsltid", "utm_source", "utm_medium", "utm_campaign",
    "utm_term", "utm_content", "fbclid", "gclid", "ref",
    "source", "mc_cid", "mc_eid",
})


def clean_url(raw_url: str) -> str:
    """
    Strip known tracking/referral query parameters from a URL and remove
    any URL fragment (#...). The cleaned URL is stored in the DB and used
    for all downstream processing.
    """
    try:
        parsed = urlparse(raw_url.strip())
        clean_params = {
            k: v for k, v in parse_qs(parsed.query).items()
            if k.lower() not in _TRACKING_PARAMS
        }
        clean_query = urlencode(clean_params, doseq=True)
        cleaned = urlunparse((
            parsed.scheme, parsed.netloc, parsed.path,
            parsed.params, clean_query, ""  # always strip fragment
        ))
        return cleaned.rstrip("?")
    except Exception:
        return raw_url.strip()


async def validate_url_reachable(url: str) -> None:
    """
    Check that a direct company URL is reachable.
    Sends a HEAD request with a real browser User-Agent to avoid trivial 403s.
    Falls back to GET if HEAD is not allowed.
    NOT called for platform URLs — those are never fetched directly.
    """
    try:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        }
        async with httpx.AsyncClient(verify=False, timeout=10.0, headers=headers) as client:
            try:
                response = await client.head(url, follow_redirects=True)
                # Some servers don't support HEAD — fall back to GET
                if response.status_code in [404, 405, 501]:
                    response = await client.get(url, follow_redirects=True)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                raise InvalidURLException(url, f"Failed to connect to host: {str(e)}")
            except Exception as e:
                raise InvalidURLException(url, f"Request validation failed: {str(e)}")

            if response.status_code >= 400:
                raise InvalidURLException(
                    url,
                    f"Target server returned HTTP {response.status_code}. "
                    "Please verify the URL is correct and publicly accessible."
                )
    except InvalidURLException:
        raise
    except Exception as e:
        raise InvalidURLException(url, f"Unexpected error during reachability check: {str(e)}")


@router.post("/detect-platform", response_model=PlatformDetectResponse, status_code=status.HTTP_200_OK)
async def detect_platform_endpoint(payload: dict):
    """
    Lightweight synchronous endpoint — no DB writes.
    Instantly detects if a submitted URL belongs to a known platform.
    Cleans tracking parameters before detection so the badge shows correctly
    even when Google-referral URLs (with ?srsltid=...) are pasted.

    Body: { "url": "https://www.indiamart.com" }
    """
    raw_url = payload.get("url", "").strip()
    if not raw_url:
        return PlatformDetectResponse(
            is_platform=False,
            platform_name=None,
            platform_type="unknown",
            message="No URL provided.",
        )

    url = clean_url(raw_url)   # strip tracking tokens before detection
    result = detect_platform(url)

    if result.platform_type == "disabled":
        # Known platform but API key not configured — send clear warning
        reason = result.config.get("disabled_reason", "API key not configured")
        message = (
            f"Google Maps search is not available \u2014 {reason}. "
            "Try a direct company URL, IndiaMART, or Tradeindia instead."
        )
    elif result.is_platform:
        message = (
            f"{result.platform_key} detected \u2014 will search for companies "
            f"and deep-scrape each one individually."
        )
    else:
        message = "Direct company URL detected \u2014 will deep-scrape this site."

    return PlatformDetectResponse(
        is_platform=result.is_platform,
        platform_name=result.platform_key,
        platform_type=result.platform_type,
        message=message,
    )


@router.post("/", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def create_job(payload: JobCreate, db: AsyncSession = Depends(get_db)):
    """
    Submit a URL to queue a B2B Lead scraping and scoring job.

    Accepts either:
    - A direct company URL (e.g. https://www.example-mfg.com)
    - A platform URL (e.g. https://www.indiamart.com)

    Flow:
    1. Strip tracking parameters from the URL
    2. Detect if it is a known platform
    3. For platform URLs: skip reachability check (we never fetch them directly)
    4. For direct company URLs: validate reachability with a browser User-Agent
    5. Create the job record and launch the background pipeline task
    """
    # 1. Strip tracking/referral params (e.g. ?srsltid=, ?utm_source=, ?fbclid=)
    cleaned_url = clean_url(payload.url)
    if cleaned_url != payload.url:
        logger.info(f"URL cleaned: '{payload.url}' → '{cleaned_url}'")

    # 2. Detect platform on the cleaned URL
    detection = detect_platform(cleaned_url)

    # 3. Reachability check — only for direct company URLs
    #    Platform URLs (IndiaMART, Tradeindia, etc.) block HEAD requests and
    #    are never fetched directly — we only use them for domain detection.
    if not detection.is_platform:
        await validate_url_reachable(cleaned_url)

    # 4. Create ScrapeJob record with all known fields
    new_job = ScrapeJob(
        url=cleaned_url,  # always store the cleaned URL
        status="pending",
        progress=0,
        progress_message="Job queued. Preparing processing engine...",
        total_pages_scraped=0,
        input_mode="platform_search" if detection.is_platform else "direct",
        platform_key=detection.platform_key,
        platform_type=detection.platform_type,
        search_product=payload.product,
        search_location=f"{payload.location}, India",
        queries_used=[],
        companies_harvested=0,
        companies_pre_filtered_out=0,
    )
    db.add(new_job)
    await db.commit()
    await db.refresh(new_job)

    logger.info(
        f"Job {new_job.id} created — mode={new_job.input_mode}, "
        f"platform={new_job.platform_key}, product={payload.product}, "
        f"location={payload.location}, max_results={payload.max_results}"
    )

    # 4. Launch background task with new signature
    asyncio.create_task(
        run_pipeline(
            job_id=str(new_job.id),
            url=payload.url,
            product=payload.product,
            location=payload.location,
            max_results=payload.max_results,
            db=db,
        )
    )

    # 5. Return immediately with platform detection info
    return JobResponse(
        job_id=new_job.id,
        status=new_job.status,
        input_mode=new_job.input_mode,
        platform_detected=new_job.platform_key,
    )


@router.get("/{job_id}", response_model=JobDetailResponse)
async def get_job(job_id: UUID, db: AsyncSession = Depends(get_db)):
    """
    Retrieve full job status, progress, and platform metadata.
    If the job is done, includes a calculated lead synthesis summary.
    """
    result = await db.execute(select(ScrapeJob).where(ScrapeJob.id == job_id))
    job = result.scalar_one_or_none()

    if not job:
        raise JobNotFoundException(job_id)

    detail = JobDetailResponse.model_validate(job)

    if job.status == "done":
        total_result = await db.execute(
            select(func.count(Lead.id)).where(Lead.job_id == job_id)
        )
        total_leads = total_result.scalar() or 0

        top_result = await db.execute(
            select(func.max(Lead.score)).where(Lead.job_id == job_id)
        )
        top_score = top_result.scalar() or 0.0

        high_conf_result = await db.execute(
            select(func.count(Lead.id)).where(Lead.job_id == job_id, Lead.confidence == "high")
        )
        high_confidence_count = high_conf_result.scalar() or 0

        detail.summary = JobSummary(
            total_leads=total_leads,
            top_score=float(top_score),
            high_confidence_count=high_confidence_count,
        )

    return detail


@router.get("/{job_id}/leads", response_model=List[LeadResponse])
async def get_job_leads(
    job_id: UUID,
    min_score: Optional[float] = Query(None, ge=1.0, le=10.0),
    confidence: Optional[str] = Query(None),
    source_platform: Optional[str] = Query(None, description="Filter by source platform, e.g. 'indiamart.com'"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve all leads discovered by a specific scraping job.
    Supports filtering by score, confidence level, source platform, and pagination.
    """
    job_check = await db.execute(select(ScrapeJob).where(ScrapeJob.id == job_id))
    if not job_check.scalar_one_or_none():
        raise JobNotFoundException(job_id)

    query = select(Lead).where(Lead.job_id == job_id)

    if min_score is not None:
        query = query.where(Lead.score >= min_score)
    if confidence is not None:
        query = query.where(Lead.confidence == confidence.lower().strip())
    if source_platform is not None:
        query = query.where(Lead.source_platform == source_platform.lower().strip())

    query = query.order_by(Lead.score.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    leads = result.scalars().all()

    return [LeadResponse.model_validate(l) for l in leads]


@router.get("/{job_id}/export")
async def export_job_leads(
    job_id: UUID,
    format: str = Query("csv", regex="^(csv|json)$"),
    db: AsyncSession = Depends(get_db),
):
    """
    Export all leads for a job as a downloadable CSV or JSON file.
    """
    job_check = await db.execute(select(ScrapeJob).where(ScrapeJob.id == job_id))
    if not job_check.scalar_one_or_none():
        raise JobNotFoundException(job_id)

    result = await db.execute(
        select(Lead).where(Lead.job_id == job_id).order_by(Lead.score.desc())
    )
    leads = result.scalars().all()

    export_data = []
    for l in leads:
        export_data.append({
            "id": str(l.id),
            "job_id": str(l.job_id),
            "company_name": l.company_name,
            "url": l.url,
            "domain": l.domain,
            "source_platform": l.source_platform,
            "score": l.score,
            "confidence": l.confidence,
            "sector": l.sector,
            "reasoning": l.reasoning,
            "evidence": json.dumps(l.evidence) if isinstance(l.evidence, (list, dict)) else l.evidence,
            "direct_cad_mention": l.direct_cad_mention,
            "cad_tools_found": json.dumps(l.cad_tools_found) if isinstance(l.cad_tools_found, (list, dict)) else l.cad_tools_found,
            "job_roles_found": json.dumps(l.job_roles_found) if isinstance(l.job_roles_found, (list, dict)) else l.job_roles_found,
            "keyword_score": l.keyword_score,
            "contact_phone": l.contact_phone or "",
            "contact_email": l.contact_email or "",
            "contact_address": l.contact_address or "",
            "pages_scraped": json.dumps(l.pages_scraped) if isinstance(l.pages_scraped, (list, dict)) else l.pages_scraped,
            "created_at": l.created_at.isoformat(),
        })

    if format == "json":
        return Response(
            content=json.dumps(export_data, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename=leads_job_{job_id}.json"},
        )
    else:
        df = pd.DataFrame(export_data) if export_data else pd.DataFrame(columns=list(export_data[0].keys()) if export_data else [])
        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        return Response(
            content=csv_buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=leads_job_{job_id}.csv"},
        )


@router.get("/{job_id}/debug")
async def get_job_debug(job_id: UUID, db: AsyncSession = Depends(get_db)):
    """
    Returns internal pipeline state counts for a job without reading server logs.

    Useful for diagnosing zero-result runs — shows exactly how many companies
    were harvested, how many were filtered out, and how many leads were saved.

    Hit in browser: GET /api/v1/jobs/{id}/debug
    """
    result = await db.execute(select(ScrapeJob).where(ScrapeJob.id == job_id))
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    total_leads = await db.scalar(
        select(func.count(Lead.id)).where(Lead.job_id == job_id)
    )

    leads_by_platform = {}
    platform_rows = await db.execute(
        select(Lead.source_platform, func.count(Lead.id))
        .where(Lead.job_id == job_id)
        .group_by(Lead.source_platform)
    )
    for platform, count in platform_rows.all():
        leads_by_platform[platform] = count

    return {
        "job_id": str(job_id),
        "status": job.status,
        "progress": job.progress,
        "progress_message": job.progress_message,
        "input_mode": job.input_mode,
        "platform_key": job.platform_key,
        "platform_type": job.platform_type,
        "search_product": job.search_product,
        "search_location": job.search_location,
        "queries_used": job.queries_used,
        "companies_harvested": job.companies_harvested,
        "companies_pre_filtered_out": job.companies_pre_filtered_out,
        "companies_deep_scraped": (job.companies_harvested or 0) - (job.companies_pre_filtered_out or 0),
        "total_leads_saved": total_leads or 0,
        "leads_by_platform": leads_by_platform,
        "error_message": job.error_message,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }
