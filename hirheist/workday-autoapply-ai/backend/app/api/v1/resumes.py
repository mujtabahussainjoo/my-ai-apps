import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.models import Resume
from app.schemas.job import ResumeOut
from app.services.resume.parser import parse_resume

router = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


def save_resume_file(data: bytes, suffix: str) -> str:
    """Persist the uploaded resume so browser automation can attach it later."""
    directory = os.path.join(os.getcwd(), "data", "resumes")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"{uuid.uuid4().hex}{suffix}")
    with open(path, "wb") as handle:
        handle.write(data)
    return path


@router.get("", response_model=list[ResumeOut])
def list_resumes(db: Session = Depends(get_db)):
    return db.query(Resume).order_by(Resume.created_at.desc()).all()


@router.post("", response_model=ResumeOut, status_code=201)
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db)):
    suffix = ("." + (file.filename or "").rsplit(".", 1)[-1].lower()) if "." in (file.filename or "") else ""
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed: {sorted(ALLOWED_EXTENSIONS)}")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")

    try:
        parsed = parse_resume(data, suffix)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    resume = Resume(
        filename=file.filename or f"resume-{uuid.uuid4().hex}{suffix}",
        content_type=file.content_type or "application/octet-stream",
        raw_text=parsed.text,
        skills=parsed.skills,
        years_experience=parsed.years_experience,
        experience=parsed.experience,
        file_path=save_resume_file(data, suffix),
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)
    return resume


@router.get("/{resume_id}", response_model=ResumeOut)
def get_resume(resume_id: int, db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume


@router.delete("/{resume_id}", status_code=204)
def delete_resume(resume_id: int, db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    db.delete(resume)
    db.commit()
