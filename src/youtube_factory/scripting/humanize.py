"""Pre-publish humanizing rewrite pass.

Patterns adapted from blader/humanizer (MIT) and Wikipedia "Signs of AI writing".
This edits copy toward natural, human-sounding phrasing; it does not bypass
detectors and must preserve every fact, name, and number exactly.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from youtube_factory.common.errors import ValidationIssue

if TYPE_CHECKING:
    from youtube_factory.scripting.scripts import Script

HUMANIZER_VERSION = "humanizer-patterns-v1"

PATTERN_GUIDANCE = (
    "Apply these editing rules: "
    "(1) Avoid forced triads and rule-of-three lists; use the number of items the "
    "content actually needs. "
    "(2) Cut inflated significance language such as 'pivotal', 'game-changer', "
    "'testament to', 'crucial moment', and 'stands as a reminder'. "
    "(3) Remove puffery adjectives ('fascinating', 'remarkable', 'stunning', "
    "'beautiful tapestry') unless the plain wording needs them. "
    "(4) Delete chatbot residue such as 'Great question!', 'Certainly!', "
    "'Let's dive in', and 'I hope this helps'. "
    "(5) Vary sentence openings and rhythm; do not start consecutive sentences "
    "the same way and mix short and longer sentences. "
    "(6) Prefer simple, everyday verbs over inflated ones ('use' over 'utilize', "
    "'shows' over 'underscores'). "
    "(7) Avoid end-loaded symbolic closers that turn a plain fact into a grand "
    "metaphor. "
    "(8) Cut shallow '-ing' filler tails ('highlighting...', 'showcasing...', "
    "'underscoring...') that add no information. "
    "(9) Drop stock transitions and AI-typical glue ('furthermore', 'moreover', "
    "'in conclusion', 'it's worth noting') where they pad rather than connect. "
    "(10) Replace abstract nominalisations with concrete subjects and verbs. "
    "(11) Keep the tone plain and direct; state the fact instead of announcing "
    "its importance. "
    "(12) Do not add new facts, claims, examples, or opinions."
)


def _numbers(text: str) -> list[str]:
    return sorted(re.findall(r"\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?", text))


def humanize_text(provider: Any, text: str, language: str, kind: str = "text",
                  attempts: int = 3) -> str:
    if not text.strip():
        return text
    expected = _numbers(text)
    numbers_note = (
        "\nCRITICAL: the text contains exactly these numbers: "
        f"{', '.join(expected)}. The rewrite MUST contain exactly these "
        "numbers, unchanged."
        if expected
        else "\nCRITICAL: the text contains NO numbers. Do not introduce any digits."
    )
    produced: list[str] | None = None
    rewritten = ""
    for attempt in range(attempts):
        prompt = (
            "Humanize this text: rewrite it to sound like natural human writing "
            "while preserving ALL numbers, names, and facts exactly as given.\n"
            f"Language: {language} (rewrite in this same language; for hi/gu write "
            "naturally in-language, not a literal word-for-word translation).\n"
            f"Kind: {kind}\n"
            f"Rules:\n{PATTERN_GUIDANCE}\n"
            f"{numbers_note}"
            + (
                f"\nYour previous rewrite failed the number check: it produced "
                f"{produced} but the original contains {expected}. Keep exactly "
                f"the original numbers."
                if produced is not None
                else ""
            )
            + '\nReturn JSON only: {"text": "<rewritten text>"}\n'
            f"<<<TEXT\n{text}\nTEXT>>>"
        )
        result = provider.complete_json(prompt)
        raw = result.data.get("text") if isinstance(result.data, dict) else None
        if not isinstance(raw, str) or not raw.strip():
            raise ValidationIssue(f"humanize returned empty text for kind={kind}")
        rewritten = raw.strip()
        produced = _numbers(rewritten)
        if produced == expected:
            return rewritten
    raise ValidationIssue(
        f"humanize altered numeric facts for kind={kind} after {attempts} attempts: "
        f"{expected} != {produced} (original: {text[:160]!r})"
    )


def humanize_script(provider: Any, script: Script) -> Script:
    def rewrite(value: str, kind: str) -> str:
        if not value.strip():
            return value
        return humanize_text(provider, value, script.language, kind=kind)

    humanized = script.model_copy(
        update={
            "title": rewrite(script.title, "title"),
            "hook": rewrite(script.hook, "hook"),
            "intro": rewrite(script.intro, "intro"),
            "ending": rewrite(script.ending, "ending"),
            "cta": rewrite(script.cta, "cta"),
            # Scene narration is the text actually spoken in the video —
            # it must pass through the humanizer too, not just the
            # metadata fields. visual_direction is renderer guidance that
            # never reaches the audience, so it is left untouched.
            "scenes": [
                scene.model_copy(
                    update={"narration": rewrite(scene.narration, "scene_narration")}
                )
                for scene in script.scenes
            ],
            "humanized": True,
            "humanizer_version": HUMANIZER_VERSION,
        }
    )
    return humanized.model_copy(
        update={"estimated_duration_seconds": humanized.estimate_duration()}
    )
