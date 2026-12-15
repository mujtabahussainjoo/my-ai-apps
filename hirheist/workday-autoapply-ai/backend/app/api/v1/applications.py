import asyncio
from datetime import datetime
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db
from app.models import Application, ApplicationStatus, Profile, Resume
from app.schemas.job import (
    ApplicationCreate,
    ApplicationOut,
    ApplyRequest,
    DirectApplyRequest,
)
from app.services.ai.cover_letter import CoverLetterGenerator
from app.services.applications.runner import apply_to_job
from app.services.browser.workday_client import WorkdayClient

router = APIRouter()


@router.get("", response_model=list[ApplicationOut])
def list_applications(status: str | None = None, db: Session = Depends(get_db)):
    query = db.query(Application)
    if status:
        try:
            query = query.filter(Application.status == ApplicationStatus(status))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}") from exc
    return query.order_by(Application.created_at.desc()).all()


@router.post("", response_model=ApplicationOut, status_code=201)
def create_application(payload: ApplicationCreate, db: Session = Depends(get_db)):
    application = Application(**payload.model_dump())
    db.add(application)
    db.commit()
    db.refresh(application)
    return application


@router.get("/{application_id}", response_model=ApplicationOut)
def get_application(application_id: int, db: Session = Depends(get_db)):
    application = db.get(Application, application_id)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


@router.delete("/{application_id}", status_code=204)
def delete_application(application_id: int, db: Session = Depends(get_db)):
    application = db.get(Application, application_id)
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    db.delete(application)
    db.commit()


@router.post("/apply", response_model=list[ApplicationOut])
async def apply(payload: ApplyRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    query = db.query(Application).filter(Application.status == ApplicationStatus.pending)
    if payload.application_ids:
        query = query.filter(Application.id.in_(payload.application_ids))
    pending = query.all()
    if not pending:
        raise HTTPException(status_code=400, detail="No pending applications to process")

    # Process in the background — a Workday apply run can take several minutes.
    for application in pending:
        background_tasks.add_task(_run_application_background, application.id)

    db.commit()
    for application in pending:
        db.refresh(application)
    return pending


async def _run_application_background(application_id: int) -> None:
    """Run the browser automation for one application with its own DB session."""
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        application = db.get(Application, application_id)
        if not application:
            return
        async with WorkdayClient(
            headless=settings.headless_browser, proxy_url=settings.browser_proxy_url
        ) as client:
            await _process_application(application, None, client, db)
    except Exception as exc:  # noqa: BLE001
        application = db.get(Application, application_id)
        if application:
            application.status = ApplicationStatus.failed
            application.error_message = f"Automation failed: {exc}"
            db.commit()
    finally:
        db.close()


async def _process_application(
    application: Application,
    cover_letter_gen: CoverLetterGenerator | None,
    client: WorkdayClient | None,
    db: Session,
) -> Application:
    cover_letter = None
    if cover_letter_gen and application.details.get("description"):
        try:
            cover_letter = await cover_letter_gen.generate(
                job_title=application.job_title,
                company=application.company,
                job_description=application.details["description"],
                candidate_summary=application.details.get("candidate_summary") or "",
            )
        except Exception:  # noqa: BLE001
            cover_letter = None

    error = None
    if client is not None:
        profile = db.get(Profile, application.profile_id) if application.profile_id else None
        resume = db.get(Resume, application.resume_id) if application.resume_id else None
        ok, error = await apply_to_job(client, application, profile, resume.file_path if resume else None, db)
        if error:
            application.status = ApplicationStatus.failed
            application.error_message = error
        else:
            application.status = ApplicationStatus.submitted
            application.submitted_at = datetime.utcnow()
    application.cover_letter = cover_letter
    db.commit()
    db.refresh(application)
    return application


@router.post("/apply-direct", response_model=ApplicationOut)
async def apply_direct(
    payload: DirectApplyRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)
):
    """One-shot apply: create an application from a Workday job URL and run
    the auto-fill/submit flow in the background (poll the application status)."""
    parsed = urlparse(payload.job_url)
    if "myworkdayjobs.com" not in parsed.netloc:
        raise HTTPException(status_code=400, detail="job_url must be a Workday posting URL")

    company = parsed.netloc.split(".")[0]
    job_title = parsed.path.rstrip("/").split("/")[-1]
    if "_" in job_title:
        job_title = job_title.rsplit("_", 1)[0]
    job_title = job_title.replace("-", " ").title()

    application = Application(
        profile_id=payload.profile_id,
        resume_id=payload.resume_id,
        job_title=job_title,
        company=company,
        job_url=payload.job_url,
        details={},
    )
    db.add(application)
    db.commit()
    db.refresh(application)

    if payload.auto_submit:
        background_tasks.add_task(_run_application_background, application.id)
    return application


@router.post("/run-search-and-apply", response_model=list[ApplicationOut])
async def run_search_and_apply(
    keywords: str,
    location: str | None = None,
    company: str | None = None,
    profile_id: int | None = None,
    resume_id: int | None = None,
    max_results: int = 5,
    db: Session = Depends(get_db),
):
    profile = db.get(Profile, profile_id) if profile_id else db.query(Profile).first()
    resume = db.get(Resume, resume_id) if resume_id else db.query(Resume).first()

    try:
        async with WorkdayClient(
            headless=settings.headless_browser, proxy_url=settings.browser_proxy_url
        ) as client:
            listings = await client.search_jobs(
                keywords=keywords, location=location, company=company, limit=max_results
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Job search failed: {exc}") from exc

    created = []
    for listing in listings:
        exists = (
            db.query(Application)
            .filter(Application.job_url == listing.url)
            .first()
        )
        if exists:
            continue
        application = Application(
            profile_id=profile.id if profile else None,
            resume_id=resume.id if resume else None,
            job_title=listing.title,
            company=listing.company,
            job_url=listing.url,
            location=listing.location,
            details={"description": listing.description or ""},
        )
        db.add(application)
        created.append(application)
    db.commit()
    for app_obj in created:
        db.refresh(app_obj)
    return created
