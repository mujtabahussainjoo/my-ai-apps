"""Contact-detail extraction + the structured collect-details contract.

Guest chats have no authenticated identity, so agents that need one (order
lookup) ask the customer for contact details. Two channels feed the same
per-conversation ``contact_details`` record:

- **Prose:** customers volunteer details in normal messages;
  :func:`extract_details` pulls them out deterministically BEFORE PII masking
  (emails are masked in LLM context but must stay usable as tool parameters).
- **Structured:** agents emit a ``required_details`` form spec (see
  :func:`detail_form_spec`); clients render it as labeled fields and submit
  the values as the turn's ``details`` payload.

Only detail-collection turns use the structured form — every other answer
stays normal prose.
"""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

_NAME_RE = re.compile(
    r"\b(?:my name(?:'s)? is|name(?:'s)? is|name\s*[:\-])"
    r"\s*([A-Za-z][A-Za-z' -]{1,60})",
    re.IGNORECASE,
)

# Loose intros ("i am Mujtaba", "this is Jane Doe") — names are the run of
# capitalized words right after the cue; anything lowercase is not a name.
_NAME_HINT_RE = re.compile(r"\b(?:i am|i'm|this is)\s+((?:[A-Z][A-Za-z'’-]+\s?){1,4})")

_NAME_TRAILING_FILLER = frozenset(
    {"and", "but", "email", "address", "phone", "is", "my", "the"}
)

DETAIL_FIELDS: dict[str, dict[str, Any]] = {
    "name": {
        "label": "Name",
        "type": "text",
        "placeholder": "Your full name",
        "required": False,
    },
    "email": {
        "label": "Email",
        "type": "email",
        "placeholder": "you@example.com",
        "required": True,
    },
}


def extract_details(message: str) -> dict[str, str]:
    """Extract contact details the customer volunteered in a raw message."""
    found: dict[str, str] = {}
    email = EMAIL_RE.search(message)
    if email:
        found["email"] = email.group(0).lower()
    name = _NAME_RE.search(message) or _NAME_HINT_RE.search(message)
    if name:
        # Cut at coordination phrases ("Mujtaba and my email is ...").
        candidate = re.split(r"\b(?:and|with|but|also)\b", name.group(1), flags=re.IGNORECASE)[0]
        words = candidate.strip().split()
        while words and words[-1].lower() in _NAME_TRAILING_FILLER:
            words.pop()
        if words:
            found["name"] = " ".join(words)
    return found


def detail_form_spec(keys: list[str]) -> list[dict[str, Any]]:
    """Client form spec for the requested detail fields (order preserved)."""
    return [{"key": key, **DETAIL_FIELDS[key]} for key in keys if key in DETAIL_FIELDS]


def merge_details(*sources: dict[str, Any] | None) -> dict[str, str]:
    """Merge detail dicts; later sources win, junk keys/values are dropped."""
    merged: dict[str, str] = {}
    for source in sources:
        if not source:
            continue
        for key, value in source.items():
            if key not in DETAIL_FIELDS or value is None:
                continue
            value = str(value).strip()[:200]
            if not value:
                continue
            if key == "email" and not EMAIL_RE.fullmatch(value):
                continue
            merged[key] = value.lower() if key == "email" else value
    return merged
