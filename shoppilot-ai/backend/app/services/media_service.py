"""Media storage service: tenant branding assets (logos).

Files live under ``settings.media_root``; the database stores only the
relative path. Uploads are sniffed by magic bytes (never trusting the
client-supplied filename or content type) and restricted to raster image
formats — SVG is rejected because it can carry active content.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import ValidationFailedError

MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2 MB

# Magic-byte signatures for the accepted formats.
_MAGIC: tuple[tuple[str, bytes], ...] = (
    ("png", b"\x89PNG\r\n\x1a\n"),
    ("jpeg", b"\xff\xd8\xff"),
    ("webp", b"RIFF"),
)

MIME_TYPES: dict[str, str] = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}


def _sniff_format(data: bytes) -> str:
    """Return the internal format name from magic bytes, or raise."""
    for fmt, magic in _MAGIC:
        if data.startswith(magic):
            if fmt == "webp" and data[8:12] != b"WEBP":
                continue
            return fmt
    raise ValidationFailedError("Logo must be a PNG, JPEG or WEBP image.")


class MediaService:
    """Filesystem-backed storage for tenant media assets."""

    def __init__(self) -> None:
        self.root = Path(get_settings().media_root).resolve()

    def save_logo(self, tenant_id: uuid.UUID, upload: UploadFile, data: bytes) -> str:
        """Validate and persist a tenant logo; returns the relative path."""
        if len(data) > MAX_LOGO_BYTES:
            raise ValidationFailedError("Logo must be 2 MB or smaller.")
        if not data:
            raise ValidationFailedError("Logo file is empty.")
        fmt = _sniff_format(data)

        directory = self.root / "logos" / str(tenant_id)
        directory.mkdir(parents=True, exist_ok=True)
        # Replace any previous file so exactly one logo exists per tenant.
        for existing in directory.iterdir():
            if existing.is_file():
                existing.unlink()
        filename = f"logo.{fmt}"
        (directory / filename).write_bytes(data)
        return f"logos/{tenant_id}/{filename}"

    def resolve(self, relative_path: str) -> Path:
        """Resolve a stored relative path, refusing traversal outside root."""
        resolved = (self.root / relative_path).resolve()
        if self.root not in resolved.parents:
            raise ValidationFailedError("Invalid media path.")
        return resolved

    def delete(self, relative_path: str) -> None:
        """Remove a single stored file if present."""
        resolved = self.resolve(relative_path)
        resolved.unlink(missing_ok=True)

    def content_type(self, relative_path: str) -> str:
        """Content type inferred from the stored extension."""
        return MIME_TYPES.get(Path(relative_path).suffix.lstrip("."), "application/octet-stream")
