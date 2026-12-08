"""Document parsing + cleaning + chunking."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import structlog

logger = structlog.get_logger(__name__)

_WHITESPACE_RE = re.compile(r"[ \t]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class Chunk:
    """One chunk of a parsed document."""

    index: int
    content: str
    token_estimate: int


def clean_text(text: str) -> str:
    """Normalize whitespace and strip noise."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WHITESPACE_RE.sub(" ", text)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def parse_document(content: bytes | str, mime_type: str | None, filename: str) -> str:
    """Extract text from PDF, DOCX, TXT or Markdown payloads."""
    lowered = (mime_type or "").lower()
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if "pdf" in lowered or suffix == "pdf":
        from io import BytesIO

        from pypdf import PdfReader

        reader = PdfReader(BytesIO(content if isinstance(content, bytes) else content.encode()))
        return clean_text("\n\n".join(page.extract_text() or "" for page in reader.pages))
    if "wordprocessingml" in lowered or suffix == "docx":
        from io import BytesIO

        import docx as docx_module

        data = content if isinstance(content, bytes) else content.encode()
        document = docx_module.Document(BytesIO(data))
        return clean_text("\n".join(p.text for p in document.paragraphs))
    # txt / md / anything else: decode as text
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    return clean_text(text)


def chunk_text(
    text: str,
    *,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> list[Chunk]:
    """Sliding-window chunking with overlap on paragraph boundaries when possible."""
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size.")
    text = text.strip()
    if not text:
        return []
    chunks: list[Chunk] = []
    start = 0
    index = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            # Prefer a paragraph or sentence boundary inside the window.
            window = text[start:end]
            boundary = max(window.rfind("\n\n"), window.rfind(". "))
            if boundary > chunk_size // 2:
                end = start + boundary + 1
        content = text[start:end].strip()
        if content:
            chunks.append(Chunk(index=index, content=content, token_estimate=len(content) // 4))
            index += 1
        if end >= len(text):
            break
        start = max(end - chunk_overlap, start + 1)
    return chunks


def batch_texts(texts: Sequence[str], batch_size: int = 64) -> list[list[str]]:
    """Split texts into embedding batches."""
    return [list(texts[i : i + batch_size]) for i in range(0, len(texts), batch_size)]
