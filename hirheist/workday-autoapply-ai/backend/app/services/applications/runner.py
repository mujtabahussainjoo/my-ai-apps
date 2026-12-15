"""Drives the browser to submit a single application."""

import secrets

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Application, Profile, WorkdayAccount
from app.services.browser.workday_client import WorkdayClient


def get_or_create_password(db: Session, email: str) -> str:
    """Reuse the Workday account password for this email, or mint a new one."""
    if settings.workday_password:
        return settings.workday_password
    account = db.query(WorkdayAccount).filter(WorkdayAccount.email == email).first()
    if account:
        return account.password
    password = generate_account_password()
    db.add(WorkdayAccount(email=email, password=password))
    db.commit()
    return password


def generate_account_password() -> str:
    """Strong password for Workday account creation (12+ chars, mixed)."""
    while True:
        password = "Wd!" + secrets.token_urlsafe(9)
        if (
            any(c.isupper() for c in password)
            and any(c.islower() for c in password)
            and any(c.isdigit() for c in password)
            and len(password) >= 12
        ):
            return password


def build_fields(db: Session, profile: Profile | None) -> tuple[dict[str, str], str]:
    """Map a candidate profile to Workday's standard data-automation-ids.
    Returns (fields, account_password)."""
    if not profile:
        return {}, ""
    fields: dict[str, str] = {}
    name_parts = (profile.full_name or "").split()
    if name_parts:
        fields["legalNameSection_firstName"] = name_parts[0]
        fields["legalNameSection_lastName"] = " ".join(name_parts[1:])
        fields["firstName"] = name_parts[0]
        fields["lastName"] = " ".join(name_parts[1:])
    if profile.email:
        fields["email"] = profile.email
    if profile.phone:
        fields["phone"] = profile.phone
    if profile.location:
        fields["location"] = profile.location
        fields["location-city"] = profile.location
    if profile.linkedin_url:
        fields["linkedin"] = profile.linkedin_url
        fields["linkedinUrl"] = profile.linkedin_url
    # Account password: reused per email so created accounts stay usable.
    password = get_or_create_password(db, profile.email)
    fields["password"] = password
    fields["verifyPassword"] = password
    fields["passwordConfirm"] = password
    fields["signUpDetails_password"] = password
    fields["signUpDetails_confirmPassword"] = password
    return fields, password


async def apply_to_job(
    client: WorkdayClient,
    application: Application,
    profile: Profile | None,
    resume_path: str | None,
    db: Session,
) -> tuple[bool, str | None]:
    """Attempt to fill and submit an application. Returns (ok, error)."""
    creds = (
        (settings.workday_email, settings.workday_password)
        if settings.workday_email and settings.workday_password
        else None
    )

    try:
        description = await client.get_job_description(application.job_url)
        application.details = {**application.details, "description": description}
    except Exception as exc:  # noqa: BLE001
        # The apply page itself may still load even if description extraction
        # fails; continue with the flow.
        application.details = {**application.details, "description_error": str(exc)}

    try:
        fields, account_password = build_fields(db, profile)
        application.details = {
            **application.details,
            "workday_account_email": profile.email if profile else None,
            "workday_account_password": account_password if profile else None,
        }
        ok, steps = await client.apply_to_job(
            url=application.job_url,
            fields=fields,
            upload_path=resume_path,
            creds=creds,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"Form submission error: {exc}"

    application.details = {**application.details, "automation_steps": steps}
    if not ok:
        return False, "Did not reach the confirmation screen (see automation_steps in details)"
    return True, None
