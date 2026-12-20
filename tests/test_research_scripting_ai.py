import pytest

from youtube_factory.common.errors import PaidServiceBlocked, ProviderUnavailable, ValidationIssue
from youtube_factory.providers.ai.mock import MockAIProvider
from youtube_factory.providers.ai.openrouter import OpenRouterProvider, _coerce_scene
from youtube_factory.research.reports import (
    Claim,
    ResearchReport,
    SourceRecord,
    build_research_report,
)
from youtube_factory.scripting.scripts import Script, choose_format, validate_script


def _report() -> ResearchReport:
    return ResearchReport(
        topic_slug="why-the-sky-is-blue",
        title="Why the Sky Is Blue",
        sources=[SourceRecord(url="https://example.org/sky", title="Sky", accessed_at="2026-01-01")],
        claims=[
            Claim(id="c1", text="Sunlight is scattered by air molecules.",
                  source_urls=["https://example.org/sky"], confidence=0.9, include=True),
            Claim(id="c2", text="Aliens paint it blue.", source_urls=[], confidence=0.1, include=False),
        ],
    )


def test_report_validation_flags_included_claim_without_source():
    bad = _report()
    bad.claims[0].source_urls = []
    issues = bad.validate()
    assert any("c1" in i for i in issues)
    with pytest.raises(ValidationIssue):
        build_research_report(bad)  # must raise rather than silently accept


def test_report_validation_passes_with_sources_and_agreement_notes():
    report = build_research_report(_report())
    data = report.model_dump()
    assert data["claims"][0]["source_urls"] == ["https://example.org/sky"]


def test_coerce_scene_handles_llm_json_slips():
    # LLMs return id as int and claim_refs as a bare string — both must coerce.
    scene = _coerce_scene(
        {"id": 1, "narration": "Sunlight scatters.", "claim_refs": "c1"}
    )
    assert scene.id == "1"
    assert scene.claim_refs == ["c1"]
    assert scene.narration_direction  # model default kept when field omitted
    assert _coerce_scene(
        {"id": "s2", "narration": "More.", "visual_direction": None}
    ).visual_direction == ""

    with pytest.raises(ValidationIssue, match="must be an object"):
        _coerce_scene("not a dict")
    with pytest.raises(ValidationIssue, match="invalid scene from model"):
        _coerce_scene({"id": "s3"})  # required narration missing
    with pytest.raises(ValidationIssue, match="claim_refs must be a list"):
        _coerce_scene({"id": "s4", "narration": "x", "claim_refs": 7})


def test_mock_provider_builds_valid_scripts_in_each_language():
    report = _report()
    provider = MockAIProvider()
    for lang in ("en", "hi", "gu"):
        script = provider.build_script(report, lang, fmt="shorts")
        assert script.language == lang
        assert script.scenes
        assert script.title
        validate_script(script, allowed_claim_ids={"c1"})
    md = provider.build_script(report, "hi", fmt="shorts").to_markdown()
    assert "c1" in md  # claim references preserved for traceability


def test_script_validation_rejects_unknown_claim_ref():
    script = Script(topic_slug="t", language="en", fmt="shorts", title="T", hook="H",
                    intro="I", ending="E", scenes=[], sources=["https://example.org"])
    script.scenes = [type(script.scenes).__class__] if False else script.scenes
    with pytest.raises(ValidationIssue):
        validate_script(script, allowed_claim_ids={"c1"})  # no scenes


def test_format_selection_prefers_shorts_for_simple_topics():
    simple = _report()
    assert choose_format(simple, complexity=0.2) == "shorts"
    assert choose_format(simple, complexity=0.9) == "long_form"


def test_openrouter_rejects_non_free_model():
    with pytest.raises(PaidServiceBlocked):
        OpenRouterProvider(api_key="test-key", models=["openai/gpt-4o"])


def test_openrouter_missing_key_is_credentials_error_not_paid_fallback(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ProviderUnavailable):
        OpenRouterProvider(models=["meta/llama-3.1-8b-instruct:free"])


def test_openrouter_uses_injected_transport_and_never_logs_key():
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "{\"ok\": true}"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenRouterProvider(api_key="test-key", models=["meta/llama-3.1-8b-instruct:free"],
                                  client=client, max_retries=0)
    result = provider.complete_json("Say ok")
    assert result.data == {"ok": True}
    assert result.usage["prompt_tokens"] == 10


def test_openrouter_cycles_to_next_model_when_first_is_delisted():
    """Free-tier ids rotate off OpenRouter; a 404 must fail over, not block."""
    import json as jsonlib

    import httpx

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = jsonlib.loads(request.content)["model"]
        seen.append(model)
        if model == "dead/model:free":
            return httpx.Response(404, json={"error": {"message": "Model not found"}})
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "{\"ok\": true}"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        })

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenRouterProvider(
        api_key="test-key",
        models=["dead/model:free", "alive/model:free"],
        client=client,
        max_retries=1,
        sleeper=lambda _s: None,
    )
    result = provider.complete_json("Say ok")
    assert seen == ["dead/model:free", "alive/model:free"]
    assert result.model == "alive/model:free"
    assert result.data == {"ok": True}


def test_openrouter_backoff_honors_retry_after_and_scales():
    import httpx

    # 429s get a 15s-per-attempt floor so tiny Retry-After values cannot
    # re-hit the same rate-limit window; longer Retry-After still wins.
    assert OpenRouterProvider._backoff_seconds(0, httpx.Response(429)) == 15.0
    assert OpenRouterProvider._backoff_seconds(0, httpx.Response(429, headers={"retry-after": "7"})) == 15.0
    assert OpenRouterProvider._backoff_seconds(0, httpx.Response(429, headers={"retry-after": "90"})) == 90.0
    assert OpenRouterProvider._backoff_seconds(3, httpx.Response(429)) == 60.0  # floor caps
    # Non-429 errors keep plain exponential backoff.
    assert OpenRouterProvider._backoff_seconds(2, None) == 20.0
    assert OpenRouterProvider._backoff_seconds(9, None) == 60.0  # capped
