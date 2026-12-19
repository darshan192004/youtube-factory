"""Run the offline synthetic pipeline and print a one-topic summary.

Used to generate the committed synthetic sample content under ``content/``.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from youtube_factory.pipeline import run_synthetic_pipeline
from youtube_factory.storage.records import RecordStore


def main() -> int:
    """Run ``run_synthetic_pipeline`` against the repo root and summarise it."""
    store = RecordStore(Path("."))
    summary = run_synthetic_pipeline(store)
    print("OK: synthetic pipeline complete")
    print(f"topic: {summary['topic']}")
    languages: list[str] = list(summary["languages"])
    print(f"languages: {', '.join(languages)}")
    print(f"format: {summary['format']}")
    print(f"score: {summary['score']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
