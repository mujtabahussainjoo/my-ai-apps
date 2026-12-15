"""Helpers to normalize scraped Workday text."""

import re

NOISE_PATTERNS = [
    r"^Job description\s*$",
    r"^Show more\s*$",
    r"^Show less\s*$",
    r"^\s*\d+\s+Full Time.*$",
]


def extract_description(raw: str) -> str:
    lines = [line.strip() for line in raw.splitlines()]
    cleaned: list[str] = []
    for line in lines:
        if not line:
            continue
        if any(re.match(pattern, line, flags=re.IGNORECASE) for pattern in NOISE_PATTERNS):
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()
