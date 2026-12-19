"""Scan repo text files for secret-like values; exit 1 if any are found.

Skips VCS/tooling directories, binary/media files, this script itself, and
the two modules that legitimately contain secret *pattern* definitions or
key-name lists (``common/logging.py`` and ``storage/records.py``). A value
only counts when it looks real (length >= 8 after ``=``/``:``) and is not a
known placeholder or an environment-variable reference, so names, docs, and
the intentionally fake fixtures used by the redaction tests do not flag.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {".git", ".superpowers", "__pycache__", ".venv", ".pytest_cache"}
SKIP_FILES = {
    "scripts/check_no_secrets.py",
    "src/youtube_factory/common/logging.py",
    "src/youtube_factory/storage/records.py",
}
BINARY_SUFFIXES = {
    ".avif", ".bz2", ".class", ".dll", ".dylib", ".eot", ".exe", ".gif",
    ".gz", ".ico", ".jar", ".jpeg", ".jpg", ".mov", ".mp3", ".mp4", ".onnx",
    ".pdf", ".png", ".pt", ".pth", ".pyc", ".so", ".tgz", ".ttf", ".wav",
    ".webp", ".woff", ".woff2", ".xz", ".zip",
}
# Exact intentionally-fake values used by the redaction tests, plus words
# that mark a value as a placeholder rather than a real credential.
KNOWN_FAKE_VALUES = {"test-key"}
PLACEHOLDER_MARKERS = (
    "redacted", "placeholder", "example", "your-", "your_", "xxxx",
    "changeme",
)
ENV_REFERENCE_MARKERS = ("os.environ", "os.getenv", "environ.get")

ASSIGNMENT_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret)"
    r"\s*[:=]\s*[\"']?([A-Za-z0-9_\-\./+=]{8,})"
)
SK_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}")
YA29_RE = re.compile(r"\bya29\.[A-Za-z0-9_-]{8,}")
ENV_NAME_RE = re.compile(r"[A-Z][A-Z0-9_]*")


def _is_placeholder(value: str) -> bool:
    lower = value.lower()
    if lower in KNOWN_FAKE_VALUES:
        return True
    if any(marker in lower for marker in PLACEHOLDER_MARKERS):
        return True
    # An ALL_CAPS_SNAKE value is an environment-variable name, not a secret.
    return "_" in value and ENV_NAME_RE.fullmatch(value) is not None


def _line_has_secret(line: str) -> bool:
    env_reference = any(marker in line for marker in ENV_REFERENCE_MARKERS)
    if not env_reference:
        for match in ASSIGNMENT_RE.finditer(line):
            if match.end() < len(line) and line[match.end()] == "(":
                continue  # function call (e.g. refresh_token_for(...)), not a literal value
            if not _is_placeholder(match.group(2)):
                return True
    for pattern in (SK_RE, YA29_RE):
        for match in pattern.finditer(line):
            if not _is_placeholder(match.group(0)):
                return True
    return False


def _iter_text_files(root: Path) -> Iterator[Path]:
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in BINARY_SUFFIXES:
            continue
        yield path


def main() -> int:
    """Scan the repo; return 0 if clean, 1 listing file:line findings."""
    findings: list[str] = []
    for path in _iter_text_files(REPO_ROOT):
        relative = path.relative_to(REPO_ROOT).as_posix()
        if relative in SKIP_FILES:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(lines, start=1):
            if _line_has_secret(line):
                findings.append(f"{relative}:{number}: secret-like value (redacted)")
    if findings:
        for finding in findings:
            print(finding)
        return 1
    print("OK: no secret-like values found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
