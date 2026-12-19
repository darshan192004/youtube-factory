"""Fetch configured RSS feeds, score candidates, and store Git records.

Sequential fetches only (polite rate limiting). With no feeds configured
-- or when every fetch fails -- this prints a clear message, writes
nothing, and exits 0 so the daily research workflow is a harmless no-op.
"""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from youtube_factory.common.errors import ConfigError
from youtube_factory.common.logging import redact
from youtube_factory.config.settings import Settings, load_settings
from youtube_factory.discovery.models import TopicCandidate
from youtube_factory.discovery.sources import parse_rss
from youtube_factory.scoring.scorer import (
    dedupe_candidates,
    score_candidate,
    select_topic,
)
from youtube_factory.storage.records import RecordStore

USER_AGENT = "youtube-factory/0.1 (automated research; respectful rate limits)"
FETCH_TIMEOUT = 30.0


def _load_existing_slugs(topics_dir: Path) -> list[str]:
    """Slugs of topic records already stored under ``content/topics/``."""
    slugs: list[str] = []
    if not topics_dir.is_dir():
        return slugs
    for path in sorted(topics_dir.glob("*.json")):
        slug = path.stem
        try:
            data: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict):
            stored = data.get("slug")
            if isinstance(stored, str) and stored:
                slug = stored
        if slug:
            slugs.append(slug)
    return slugs


def _fetch_candidates(
    feeds: list[str], category: str
) -> tuple[list[TopicCandidate], int]:
    """Fetch each feed sequentially; return (candidates, failure count)."""
    candidates: list[TopicCandidate] = []
    failures = 0
    with httpx.Client(
        timeout=FETCH_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        for url in feeds:
            try:
                response = client.get(url)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                failures += 1
                print(f"Warning: failed to fetch feed {url}: {redact(str(exc))}")
                continue
            try:
                candidates.extend(
                    parse_rss(response.text, source_url=url, category=category)
                )
            except ET.ParseError as exc:
                failures += 1
                print(f"Warning: could not parse feed {url}: {redact(str(exc))}")
    return candidates, failures


def main() -> int:
    """Run discovery once; write scored candidates as topic records."""
    try:
        settings: Settings = load_settings(REPO_ROOT / "config")
    except ConfigError as exc:
        print(f"ERROR: {redact(str(exc))}", file=sys.stderr)
        return 1

    feeds = settings.topics.rss_feeds
    if not feeds:
        print(
            "No RSS feeds configured (topics.rss_feeds is empty); "
            "nothing to research, nothing written."
        )
        return 0

    # rss_feeds are bare URLs with no per-feed category in config, so tag
    # candidates with the first configured category (selection below still
    # respects the configured categories / minimum score).
    category = settings.topics.categories[0] if settings.topics.categories else "general"
    candidates, failures = _fetch_candidates(feeds, category)
    if not candidates:
        print(
            f"No topic candidates fetched ({failures} feed(s) failed); "
            "nothing written."
        )
        return 0

    history = _load_existing_slugs(REPO_ROOT / "content" / "topics")
    threshold = settings.topics.duplicate_similarity_threshold
    min_score = settings.content.minimum_topic_score

    deduped = dedupe_candidates(candidates, history, threshold=threshold)
    for candidate in deduped:
        result = score_candidate(candidate, min_score=min_score)
        candidate.score = result.score
        candidate.score_explanation = list(result.explanation)

    selected = select_topic(
        deduped,
        history,
        settings.topics.categories,
        min_score=min_score,
        threshold=threshold,
    )

    store = RecordStore(REPO_ROOT)
    for candidate in deduped:
        store.write_json(
            f"content/topics/{candidate.slug}.json", candidate.model_dump()
        )

    print(f"Fetched {len(candidates)} candidate(s); stored {len(deduped)} scored.")
    if selected is not None:
        print(f"selected: {selected.slug} (score {selected.score})")
    else:
        print(f"No candidate met the minimum score ({min_score}); none selected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
