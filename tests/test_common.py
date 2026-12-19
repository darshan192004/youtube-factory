import logging

from youtube_factory.common.logging import RedactingFilter, redact
from youtube_factory.common.util import slugify


def test_slugify_is_ascii_safe_and_stable():
    assert slugify("Why Is the Sky Blue?!") == "why-is-the-sky-blue"
    assert slugify("  Multiple   Spaces--Here  ") == "multiple-spaces-here"
    assert slugify("!!!") == "untitled"


def test_redact_hides_secret_like_values():
    msg = "token=abc123secret api_key: hunter2 OPENROUTER_API_KEY=sk-xyz"
    out = redact(msg)
    assert "abc123secret" not in out
    assert "hunter2" not in out
    assert "sk-xyz" not in out
    assert "[REDACTED]" in out


def test_redacting_filter_scrubs_log_record():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "refresh_token=sekret", (), None)
    RedactingFilter().filter(record)
    assert "sekret" not in record.getMessage()
