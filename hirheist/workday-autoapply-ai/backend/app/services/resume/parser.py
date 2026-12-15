"""Resume parsing for PDF / DOCX / TXT uploads."""

import io
import re
from dataclasses import dataclass, field

from pypdf import PdfReader

SKILL_KEYWORDS = [
    "python", "javascript", "typescript", "java", "c++", "c#", "go", "rust", "sql",
    "react", "next.js", "vue", "angular", "node.js", "express", "django", "flask",
    "fastapi", "spring", "aws", "azure", "gcp", "docker", "kubernetes", "terraform",
    "postgresql", "mysql", "mongodb", "redis", "kafka", "spark", "airflow",
    "machine learning", "deep learning", "pytorch", "tensorflow", "pandas", "numpy",
    "git", "ci/cd", "jira", "rest", "graphql", "microservices", "linux",
]

EXPERIENCE_PATTERN = re.compile(r"(\d+)\+?\s*(?:years|yrs)", re.IGNORECASE)

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
STRONG_COMPANY_RX = re.compile(
    r"\b(inc|corp(oration)?|llc|ltd|limited|pvt|private|gmbh|infotech|holdings?|associates|partners|group)\b",
    re.IGNORECASE,
)
WEAK_COMPANY_RX = re.compile(
    r"(technolog|solution|system|labs|software|consult|service|industr|enterprise|analytics|networks?|communications|media|digital|studio|bank|infotech|works)",
    re.IGNORECASE,
)
ALL_CAPS_RX = re.compile(r"^[A-Z0-9 .&,\'-]{3,40}$")
ROLE_RX = re.compile(
    r"\b(engineer|develop\w*|manager|analyst|consultant|lead|senior|sr\.?|junior|jr\.?|intern|"
    r"architect|scientist|administrator|specialist|associate|executive|officer|director|"
    r"president|founder|designer|recruiter|programmer)\b",
    re.IGNORECASE,
)
EXP_HEADING_RX = re.compile(
    r"(?:^|\n)\s*[^\n:a-z0-9]*\s*((?:professional\s+|work\s+|employment\s+|career\s+)?"
    r"(?:experience|employment|work\s+history|career\s+history|professional\s+background))\s*:?\s*\n",
    re.IGNORECASE,
)
SECTION_END_RX = re.compile(
    r"\n\s*[^a-z]*(education|skills?|projects?|certifications?|summary|languages|awards|publications|achievements|courses?)\b",
    re.IGNORECASE,
)
DATE_RANGE_RX = re.compile(
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*'?\d{2,4}|\d{1,2}/\d{2,4}|\d{4})"
    r"\s*(?:[\u2013\u2014\-|]+\s*|\bto\b\s*)?"
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*'?\d{2,4}|\d{1,2}/\d{2,4}|\d{4}|"
    r"present|currently|current|now|till\s*date)",
    re.IGNORECASE,
)


@dataclass
class ParsedResume:
    text: str
    skills: list[str] = field(default_factory=list)
    years_experience: int | None = None
    experience: list[dict] = field(default_factory=list)


def _looks_company(line: str) -> bool:
    if STRONG_COMPANY_RX.search(line):
        return True
    if ROLE_RX.search(line):
        return False
    return bool(WEAK_COMPANY_RX.search(line)) or bool(ALL_CAPS_RX.match(line))


def _looks_title(line: str) -> bool:
    return bool(ROLE_RX.search(line))


def _normalize_date(raw: str) -> str | None:
    if not raw:
        return None
    t = raw.strip()
    if re.search(r"present|current|now|till", t, re.IGNORECASE):
        return "Present"
    mon = re.match(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", t, re.IGNORECASE)
    yr = re.search(r"(\d{2,4})\s*$", t)
    if mon and yr:
        year = 2000 + int(yr.group(1)) if len(yr.group(1)) == 2 else int(yr.group(1))
        return f"{MONTHS[mon.group(1).lower()]:02d}/{year}"
    if yr:
        y = yr.group(1)
        return f"20{y}" if len(y) == 2 else y
    return t


def parse_experience(text: str) -> list[dict]:
    m = EXP_HEADING_RX.search(text)
    if not m:
        return []
    section = text[m.end():]
    em = SECTION_END_RX.search(section)
    if em:
        section = section[: em.start()]

    entries: list[dict] = []
    for match in DATE_RANGE_RX.finditer(section):
        before = section[: match.start()]
        lines = [
            re.sub(r"^[-•*\s]+", "", l).strip()
            for l in before.split("\n")
        ]
        lines = [l for l in lines if len(l) > 2]
        lines = [l for l in lines if not (re.match(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", l, re.IGNORECASE) and re.search(r"\d{4}", l))]
        context = lines[-2:]

        company = title = None
        last_line = context[-1] if context else None
        prev_line = context[-2] if len(context) > 1 else None
        if last_line and _looks_company(last_line):
            company = last_line
            if prev_line and _looks_title(prev_line):
                title = prev_line
        elif last_line and _looks_title(last_line):
            title = last_line
            if prev_line and _looks_company(prev_line):
                company = prev_line
        elif last_line and prev_line and _looks_title(prev_line):
            company = last_line
            title = prev_line
        elif last_line:
            at = re.split(r"\s+at\s+|\s*@\s*|\s+[|–—-]\s+", last_line, maxsplit=1, flags=re.IGNORECASE)
            if len(at) == 2:
                title, company = at[0].strip(), at[1].strip()

        start = _normalize_date(match.group(1))
        end = _normalize_date(match.group(2))
        if entries and entries[-1]["startDate"] == start and entries[-1]["endDate"] == end:
            continue
        entries.append({
            "title": title,
            "company": company,
            "startDate": start,
            "endDate": end,
        })

    return [e for e in entries if e["company"] or e["title"]]


def _parse_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _parse_docx(data: bytes) -> str:
    from docx import Document

    document = Document(io.BytesIO(data))
    return "\n".join(p.text for p in document.paragraphs)


def _extract_skills(text: str) -> list[str]:
    lowered = text.lower()
    return [skill for skill in SKILL_KEYWORDS if skill in lowered]


def _extract_years(text: str) -> int | None:
    matches = EXPERIENCE_PATTERN.findall(text)
    return max((int(m) for m in matches), default=None)


def parse_resume(data: bytes, suffix: str) -> ParsedResume:
    if suffix == ".pdf":
        text = _parse_pdf(data)
    elif suffix == ".docx":
        text = _parse_docx(data)
    elif suffix == ".txt":
        text = data.decode("utf-8", errors="replace")
    else:
        raise ValueError(f"Unsupported extension: {suffix}")

    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ValueError("Could not extract any text from the file")

    return ParsedResume(
        text=text,
        skills=_extract_skills(text),
        years_experience=_extract_years(text),
        experience=parse_experience(text),
    )
