"""Deterministic synthetic pipeline for CI/tests (offline, no network).

Builds one fixed topic end-to-end (discovery -> scoring -> research ->
format -> per-language scripts) and writes text records via RecordStore.
All timestamps are fixed so repeated runs are byte-identical/idempotent.
"""

from __future__ import annotations

from youtube_factory.discovery.models import TopicCandidate
from youtube_factory.providers.ai.mock import MockAIProvider
from youtube_factory.research.reports import (
    Claim,
    ResearchReport,
    SourceRecord,
    build_research_report,
)
from youtube_factory.scoring.scorer import score_candidate
from youtube_factory.scripting.scripts import choose_format, validate_script
from youtube_factory.storage.records import RecordStore

LANGUAGES = ("en", "hi", "gu")
SOURCE_URL = "https://example.org/sky"
FIXED_TIMESTAMP = "2026-01-01T00:00:00Z"


def _synthetic_candidate() -> TopicCandidate:
    return TopicCandidate(
        title="Why the Sky Is Blue",
        category="science",
        discovery_date=FIXED_TIMESTAMP,
        sources=[SOURCE_URL],
        signals={
            "current_interest_proxy": 60.0,
            "search_interest_proxy": 60.0,
            "audience_relevance": 70.0,
            "competition_proxy": 40.0,
            "retention_potential": 70.0,
            "visual_potential": 60.0,
            "research_quality": 80.0,
            "evergreen": 90.0,
            "language_suitability": 80.0,
            "production_ease": 80.0,
        },
        suggested_format="shorts",
        language_editions=list(LANGUAGES),
        research_status="researched",
        selection_status="selected",
    )


def _synthetic_report(slug: str) -> ResearchReport:
    report = ResearchReport(
        topic_slug=slug,
        title="Why the Sky Is Blue",
        sources=[
            SourceRecord(
                url=SOURCE_URL,
                title="Why the Sky Is Blue (synthetic source)",
                accessed_at=FIXED_TIMESTAMP,
                kind="secondary",
            )
        ],
        claims=[
            Claim(
                id="c1",
                text=(
                    "Sunlight entering Earth's atmosphere is scattered by "
                    "tiny air molecules in all directions."
                ),
                source_urls=[SOURCE_URL],
                confidence=0.9,
                verification_notes="Cited synthetic source.",
                include=True,
            ),
            Claim(
                id="c2",
                text=(
                    "Short blue wavelengths are scattered much more strongly "
                    "than other colours — Rayleigh scattering — so the sky "
                    "appears blue."
                ),
                source_urls=[SOURCE_URL],
                confidence=0.9,
                verification_notes="Cited synthetic source.",
                include=True,
            ),
            Claim(
                id="c3",
                text="The sky is blue because it reflects the ocean.",
                source_urls=[],
                confidence=0.1,
                verification_notes="Excluded: unsupported myth, no source.",
                include=False,
            ),
        ],
        created_at=FIXED_TIMESTAMP,
    )
    return build_research_report(report)


def run_synthetic_pipeline(store: RecordStore) -> dict:
    """Run the fixed synthetic topic through the full text-record pipeline."""
    candidate = _synthetic_candidate()
    slug = candidate.slug

    score = score_candidate(candidate)
    candidate.score = score.score
    candidate.score_explanation = list(score.explanation)

    report = _synthetic_report(slug)
    fmt = choose_format(report, complexity=0.2)

    provider = MockAIProvider()
    allowed_claim_ids = report.included_claim_ids()

    topic_record = {
        **candidate.model_dump(),
        "score_result": score.model_dump(),
    }
    store.write_json(f"content/topics/{slug}.json", topic_record)
    store.write_json(f"content/research/{slug}.json", report.model_dump())

    for language in LANGUAGES:
        script = provider.build_script(report, language=language, fmt=fmt)
        validate_script(script, allowed_claim_ids=allowed_claim_ids)
        store.write_json(
            f"content/scripts/{language}/{slug}.json", script.model_dump()
        )
        store.write_text(
            f"content/scripts/{language}/{slug}.md", script.to_markdown()
        )

    return {
        "topic": slug,
        "languages": sorted(LANGUAGES),
        "format": fmt,
        "score": score.score,
    }
