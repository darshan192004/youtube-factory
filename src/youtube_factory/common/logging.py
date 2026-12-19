"""Structured logging with secret redaction applied to every record."""

from __future__ import annotations

import logging
import re
import sys

_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|"
               r"authorization|password|secret|token)(\s*[:=]\s*)[^\s\"',}]+"),
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"ya29\.[A-Za-z0-9_-]+"),
]


def redact(text: str) -> str:
    """Replace secret-like values with [REDACTED]."""
    out = text
    for pat in _SECRET_PATTERNS:
        out = pat.sub(lambda m: (m.group(1) + m.group(2) + "[REDACTED]") if m.lastindex and m.lastindex >= 2 else "[REDACTED]", out)
    return out


class RedactingFilter(logging.Filter):
    """Scrub secret-like values from log messages before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.getMessage()))
        record.args = ()
        return True


def configure_logging(level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("youtube_factory")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger
