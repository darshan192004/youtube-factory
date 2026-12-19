"""generate_scripts_for_topic: offline tests (no key, no network).

The OpenRouter network path is already covered by test_humanizer.py /
test_research_scripting_ai.py with httpx.MockTransport; here we only prove the
key/config gating, provider injection seam, and the JSON+Markdown roundtrip.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from youtube_factory.common.errors import ValidationIssue
from youtube_factory.research.reports import Claim, ResearchReport, SourceRecord
from youtube_factory.scripting.generate import (
    generate_scripts_for_topic,
    has_ai_key,
    load_ai_config,
)
from youtube_factory.scripting.scripts import Scene, Script, validate_script
from youtube_factory.storage.records import RecordStore

SLUG = "why-the-sky-is-blue"
LANGUAGES = ("en", "hi", "gu")
SOURCE_URL = "https://example.org/sky"


def _report() -> ResearchReport:
    return ResearchReport(
        topic_slug=SLUG,
        title="Why the Sky Is Blue",
        sources=[
            SourceRecord(url=SOURCE_URL, title="Sky", accessed_at="2026-01-01T00:00:00Z")
        ],
        claims=[
            Claim(
                id="c1",
                text="Sunlight is scattered by air molecules.",
                source_urls=[SOURCE_URL],
                confidence=0.9,
                include=True,
            ),
            Claim(
                id="c2",
                text="Short blue wavelengths scatter most — Rayleigh scattering.",
                source_urls=[SOURCE_URL],
                confidence=0.9,
                include=True,
            ),
            Claim(
                id="c3",
                text="Aliens paint it blue.",
                source_urls=[],
                confidence=0.1,
                include=False,
            ),
        ],
        created_at="2026-01-01T00:00:00Z",
    )


def _write_research(root: Path) -> None:
    RecordStore(root).write_json(f"content/research/{SLUG}.json", _report().model_dump())


class _StubProvider:
    """Offline AIProvider returning a valid, already-humanized script."""

    name = "stub"

    def build_script(self, report: ResearchReport, language: str, fmt: str) -> Script:
        included = [c for c in report.claims if c.include]
        scenes = [
            Scene(
                id=f"s{i + 1}",
                narration=f"[{language}] {c.text}",
                visual_direction="test title card",
                narration_direction="documentary, natural pace",
                claim_refs=[c.id],
            )
            for i, c in enumerate(included)
        ]
        script = Script(
            topic_slug=report.topic_slug,
            language=language,
            fmt=fmt,
            title=report.title,
            hook=f"[{language}] hook",
            intro=f"[{language}] intro",
            scenes=scenes,
            ending=f"[{language}] ending",
            cta=f"[{language}] cta",
            sources=[s.url for s in report.sources],
            provider="stub",
            humanized=True,
            humanizer_version="test-v1",
        )
        script.estimated_duration_seconds = script.estimate_duration()
        return script


# --- load_ai_config / has_ai_key --------------------------------------------


def test_load_ai_config_missing_file_defaults_to_mock(tmp_path):
    cfg = load_ai_config(tmp_path / "does-not-exist.yaml")
    assert cfg == {"provider": "mock", "models": []}


def test_load_ai_config_reads_openrouter_models(tmp_path):
    path = tmp_path / "ai.yaml"
    path.write_text(
        "ai:\n"
        "  provider: openrouter\n"
        "  models:\n"
        '    - "meta-llama/llama-3.3-70b-instruct:free"\n',
        encoding="utf-8",
    )
    cfg = load_ai_config(path)
    assert cfg["provider"] == "openrouter"
    assert cfg["models"] == ["meta-llama/llama-3.3-70b-instruct:free"]


def test_load_ai_config_malformed_raises(tmp_path):
    path = tmp_path / "ai.yaml"
    path.write_text("provider: openrouter\n", encoding="utf-8")  # no 'ai:' mapping
    with pytest.raises(ValidationIssue, match="'ai:' key"):
        load_ai_config(path)


def test_has_ai_key_reflects_environment(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert not has_ai_key()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    assert has_ai_key()


# --- gating (no key must never fabricate mock content) ----------------------


def test_missing_research_report_raises(tmp_path):
    store = RecordStore(tmp_path)
    with pytest.raises(ValidationIssue, match="missing research report"):
        generate_scripts_for_topic(
            store, tmp_path, SLUG, list(LANGUAGES), config_path=tmp_path / "ai.yaml"
        )


def test_no_key_raises_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    _write_research(tmp_path)
    config = tmp_path / "ai.yaml"
    config.write_text("ai:\n  provider: openrouter\n  models: []\n", encoding="utf-8")
    store = RecordStore(tmp_path)
    with pytest.raises(ValidationIssue, match="OPENROUTER_API_KEY"):
        generate_scripts_for_topic(
            store, tmp_path, SLUG, list(LANGUAGES), config_path=config
        )
    assert not (tmp_path / "content" / "scripts").exists()


def test_mock_config_with_key_still_refuses(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    _write_research(tmp_path)
    config = tmp_path / "ai.yaml"
    config.write_text("ai:\n  provider: mock\n  models: []\n", encoding="utf-8")
    store = RecordStore(tmp_path)
    with pytest.raises(ValidationIssue, match="OPENROUTER_API_KEY"):
        generate_scripts_for_topic(
            store, tmp_path, SLUG, list(LANGUAGES), config_path=config
        )


# --- provider injection + save roundtrip ------------------------------------


def test_injected_provider_writes_json_and_markdown_roundtrip(tmp_path):
    _write_research(tmp_path)
    store = RecordStore(tmp_path)
    scripts = generate_scripts_for_topic(
        store, tmp_path, SLUG, ["en", "hi"], provider_factory=lambda: _StubProvider()
    )
    assert [s.language for s in scripts] == ["en", "hi"]
    assert all(s.provider == "stub" for s in scripts)

    for lang in ("en", "hi"):
        json_path = tmp_path / "content" / "scripts" / lang / f"{SLUG}.json"
        md_path = tmp_path / "content" / "scripts" / lang / f"{SLUG}.md"
        assert json_path.exists()
        assert md_path.exists()

        loaded = Script.model_validate(json.loads(json_path.read_text(encoding="utf-8")))
        validate_script(loaded, allowed_claim_ids={"c1", "c2"})
        assert loaded.humanized is True
        assert loaded.humanizer_version == "test-v1"
        assert loaded.scenes[0].claim_refs == ["c1"]

        md = md_path.read_text(encoding="utf-8")
        assert loaded.title in md
        assert "## Sources" in md
        assert SOURCE_URL in md


def test_injected_provider_defaults_format_via_complexity(tmp_path):
    _write_research(tmp_path)
    store = RecordStore(tmp_path)
    scripts = generate_scripts_for_topic(
        store, tmp_path, SLUG, ["en"], provider_factory=lambda: _StubProvider()
    )
    # 2 included claims -> complexity 2/12 -> shorts
    assert scripts[0].fmt == "shorts"
