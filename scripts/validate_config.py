"""Validate ``config/*.yaml`` and print the enabled languages."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from youtube_factory.common.errors import ConfigError
from youtube_factory.common.logging import redact
from youtube_factory.config.settings import load_settings


def main() -> int:
    """Load settings; return 0 on success, 1 on a (redacted) ConfigError."""
    try:
        settings = load_settings("config")
    except ConfigError as exc:
        print(f"ERROR: {redact(str(exc))}", file=sys.stderr)
        return 1
    languages = settings.languages.enabled_languages()
    print(f"OK: configuration valid; enabled languages: {', '.join(languages)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
