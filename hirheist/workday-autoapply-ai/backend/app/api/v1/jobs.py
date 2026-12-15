from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db
from app.schemas.job import JobListing, JobSearchRequest
from app.services.ai.job_matcher import JobMatcher
from app.services.browser.workday_client import WorkdayClient

router = APIRouter()


@router.post("/search", response_model=list[JobListing])
async def search_jobs(payload: JobSearchRequest):
    if not payload.company:
        raise HTTPException(status_code=400, detail="`company` (Workday tenant slug) is required")
    try:
        async with WorkdayClient(headless=settings.headless_browser, proxy_url=settings.browser_proxy_url) as client:
            listings = await client.search_jobs(
                keywords=payload.keywords,
                location=payload.location,
                company=payload.company,
                limit=payload.max_results,
            )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Job search failed: {exc}") from exc
    return listings


@router.post("/match")
async def match_jobs(payload: JobSearchRequest, resume_id: int, db: Session = Depends(get_db)):
    from app.models import Resume

    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    matcher = JobMatcher()
    if not matcher.available:
        raise HTTPException(status_code=503, detail="AI provider not configured (missing API key)")
    if not payload.company:
        raise HTTPException(status_code=400, detail="`company` (Workday tenant slug) is required")

    try:
        async with WorkdayClient(headless=settings.headless_browser, proxy_url=settings.browser_proxy_url) as client:
            listings = await client.search_jobs(
                keywords=payload.keywords,
                location=payload.location,
                company=payload.company,
                limit=payload.max_results,
            )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Job search failed: {exc}") from exc

    try:
        scored = await matcher.rank_jobs(resume.raw_text, listings)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Matching failed: {exc}") from exc
    return scored
