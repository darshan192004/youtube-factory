import json

import httpx
import pytest

from youtube_factory.common.errors import ValidationIssue
from youtube_factory.providers.ai.base import CompletionResult
from youtube_factory.providers.ai.openrouter import OpenRouterProvider
from youtube_factory.research.reports import Claim, ResearchReport, SourceRecord
from youtube_factory.scripting.humanize import (
    HUMANIZER_VERSION,
    humanize_script,
    humanize_text,
)
from youtube_factory.scripting.scripts import Scene, Script


class FakeProvider:
    """Fake JSON provider keyed by the <<<TEXT ... TEXT>>> markers in the prompt."""

    def __init__(self, mapping: dict[str, str] | None = None):
        self.mapping = mapping or {}
        self.calls = 0
        self.prompts: list[str] = []

    def complete_json(self, prompt: str) -> CompletionResult:
        self.calls += 1
        self.prompts.append(prompt)
        src = prompt.split("<<<TEXT\n", 1)[1].split("\nTEXT>>>", 1)[0]
        return CompletionResult(data={"text": self.mapping.get(src, src)})


def test_humanize_text_rewrites_and_preserves_numbers():
    original = "In 1990, precisely 12,500 people gathered — a pivotal, game-changing moment!"
    rewritten = "In 1990, 12,500 people gathered for the meeting."
    fake = FakeProvider({original: rewritten})

    result = humanize_text(fake, original, "en", kind="hook")

    assert result == rewritten
    assert fake.calls == 1
    assert "Humanize" in fake.prompts[0]


def test_humanize_text_numeric_alteration_raises():
    original = "Only 42 people attended in 1990."
    fake = FakeProvider({original: "Only forty people attended in 1990."})

    with pytest.raises(ValidationIssue, match="humanize altered numeric facts"):
        humanize_text(fake, original, "en")
    # The guard re-asks before blocking — a stochastic rewrite gets a second
    # chance with the exact numbers spelled out, then fails honestly.
    assert fake.calls == 3
    assert "previous rewrite failed the number check" in fake.prompts[1]
    assert "42" in fake.prompts[1]


def test_humanize_text_retry_succeeds_after_number_mismatch():
    original = "Only 42 people attended in 1990."
    outputs = iter(
        ["Only forty people attended in 1990.", "42 people attended in 1990."]
    )

    class SeqProvider:
        def __init__(self):
            self.calls = 0
            self.prompts: list[str] = []

        def complete_json(self, prompt: str) -> CompletionResult:
            self.calls += 1
            self.prompts.append(prompt)
            return CompletionResult(data={"text": next(outputs)})

    fake = SeqProvider()

    result = humanize_text(fake, original, "en")

    assert result == "42 people attended in 1990."
    assert fake.calls == 2
    assert "previous rewrite failed the number check" in fake.prompts[1]


def test_humanize_text_empty_returned_unchanged_without_call():
    fake = FakeProvider()

    assert humanize_text(fake, "   ", "en") == "   "
    assert humanize_text(fake, "", "en") == ""
    assert fake.calls == 0


def test_humanize_script_rewrites_fields_and_preserves_scenes_and_sources():
    scenes = [
        Scene(
            id="s1",
            narration="Sunlight is scattered by air molecules.",
            visual_direction="sky animation",
            claim_refs=["c1"],
        ),
    ]
    script = Script(
        topic_slug="why-the-sky-is-blue",
        language="en",
        fmt="shorts",
        title="Why the Sky Is Blue: A Pivotal, Game-Changing Story!",
        hook="Great question! Have you ever wondered why the sky is blue?",
        intro="In this fascinating journey, we dive deep into why the sky is blue.",
        scenes=scenes,
        ending="And that, ultimately, is the beautiful tapestry of our sky.",
        cta="",
        sources=["https://example.org/sky"],
        provider="fake",
    )
    fake = FakeProvider(
        {
            script.title: "Why the Sky Is Blue",
            script.hook: "Why is the sky blue?",
            script.intro: "We look at why the sky is blue, using verified sources.",
            script.ending: "Scattered sunlight is why the sky looks blue.",
            # Scene narration (the spoken text) must pass the humanizer too.
            script.scenes[0].narration: "Air molecules scatter sunlight.",
        }
    )

    result = humanize_script(fake, script)

    assert result.title == "Why the Sky Is Blue"
    assert result.hook == "Why is the sky blue?"
    assert result.intro == "We look at why the sky is blue, using verified sources."
    assert result.ending == "Scattered sunlight is why the sky looks blue."
    assert result.cta == ""
    # Narration rewritten; renderer-only guidance untouched.
    assert result.scenes[0].narration == "Air molecules scatter sunlight."
    assert result.scenes[0].visual_direction == "sky animation"
    assert result.scenes[0].claim_refs == ["c1"]
    assert result.sources == script.sources
    assert result.humanized is True
    assert result.humanizer_version == HUMANIZER_VERSION
    assert result.estimated_duration_seconds == result.estimate_duration()
    # title, hook, intro, ending, scene narration (empty cta skipped)
    assert fake.calls == 5


def test_openrouter_build_script_humanizes_fields():
    report = ResearchReport(
        topic_slug="why-the-sky-is-blue",
        title="Why the Sky Is Blue",
        sources=[
            SourceRecord(url="https://example.org/sky", title="Sky", accessed_at="2026-01-01")
        ],
        claims=[
            Claim(
                id="c1",
                text="Sunlight is scattered by air molecules.",
                source_urls=["https://example.org/sky"],
                confidence=0.9,
                include=True,
            ),
        ],
    )
    script_payload = {
        "title": "Why the Sky Is Blue: A Pivotal Journey!",
        "hook": "Great question! Why is the sky blue?",
        "intro": "Let us dive deep into why the sky is blue.",
        "scenes": [
            {
                "id": "s1",
                "narration": "Sunlight is scattered by air molecules.",
                "visual_direction": "sky animation",
                "narration_direction": "documentary, natural pace",
                "claim_refs": ["c1"],
            }
        ],
        "ending": "That is the story of our blue sky.",
        "cta": "Follow for more.",
    }
    rewrites = {
        script_payload["title"]: "Why the Sky Is Blue",
        script_payload["hook"]: "Why is the sky blue?",
        script_payload["intro"]: "We look at why the sky is blue.",
        script_payload["ending"]: "Scattered sunlight makes the sky blue.",
        script_payload["cta"]: "Follow along for more.",
    }
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt = body["messages"][0]["content"]
        calls.append(prompt)
        if "Humanize" in prompt:
            src = prompt.split("<<<TEXT\n", 1)[1].split("\nTEXT>>>", 1)[0]
            content = json.dumps({"text": rewrites.get(src, src)})
        else:
            content = json.dumps(script_payload)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenRouterProvider(
        api_key="test-key",
        models=["meta/llama-3.1-8b-instruct:free"],
        client=client,
        max_retries=0,
    )

    script = provider.build_script(report, "en", fmt="shorts")

    assert script.title == "Why the Sky Is Blue"
    assert script.hook == "Why is the sky blue?"
    assert script.humanized is True
    assert script.humanizer_version == HUMANIZER_VERSION
    assert script.scenes[0].narration == "Sunlight is scattered by air molecules."
    # 1 script call + 6 humanize calls (title, hook, intro, ending, cta,
    # scene narration — narration not in `rewrites` passes through intact)
    assert len(calls) == 7
