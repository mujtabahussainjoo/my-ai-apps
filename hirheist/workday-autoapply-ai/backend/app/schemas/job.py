from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr


class ProfileBase(BaseModel):
    full_name: str
    email: EmailStr
    phone: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    years_of_experience: int | None = None
    skills: list[str] = []
    work_authorization: str | None = None
    desired_salary: str | None = None
    summary: str | None = None


class ProfileCreate(ProfileBase):
    pass


class ProfileUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    years_of_experience: int | None = None
    skills: list[str] | None = None
    work_authorization: str | None = None
    desired_salary: str | None = None
    summary: str | None = None


class ProfileOut(ProfileBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    content_type: str
    skills: list[str]
    years_experience: int | None
    experience: list[dict] = []

    from pydantic import field_validator

    @field_validator("experience", mode="before")
    @classmethod
    def _none_to_empty(cls, v):
        return v or []

    created_at: datetime


class JobListing(BaseModel):
    title: str
    company: str
    location: str | None = None
    url: str
    description: str | None = None
    posted_date: str | None = None


class JobSearchRequest(BaseModel):
    keywords: str
    location: str | None = None
    company: str | None = None
    max_results: int = 20


class ApplicationCreate(BaseModel):
    profile_id: int | None = None
    resume_id: int | None = None
    job_title: str
    company: str
    job_url: str
    location: str | None = None


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    profile_id: int | None
    resume_id: int | None
    job_title: str
    company: str
    job_url: str
    location: str | None
    match_score: float | None
    status: str
    cover_letter: str | None
    error_message: str | None
    details: dict = {}
    submitted_at: datetime | None
    created_at: datetime


class ApplyRequest(BaseModel):
    application_ids: list[int] | None = None
    auto_submit: bool = True
    generate_cover_letters: bool = True


class DirectApplyRequest(BaseModel):
    job_url: str
    profile_id: int | None = None
    resume_id: int | None = None
    auto_submit: bool = True
