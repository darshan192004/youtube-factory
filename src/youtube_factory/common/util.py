"""Small deterministic helpers (slugs, timestamps)."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime


def slugify(title: str) -> str:
    """ASCII-safe slug for filenames/IDs; never empty."""
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug or "untitled"


def utcnow_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalized_title_key(title: str) -> frozenset[str]:
    """Token set used for duplicate detection."""
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return frozenset(re.findall(r"[a-z0-9]+", ascii_text.lower()))
