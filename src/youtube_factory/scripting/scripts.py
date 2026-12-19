"""Per-language documentary/shorts scripts (JSON for production, Markdown for review)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from youtube_factory.common.errors import ValidationIssue
from youtube_factory.config.settings import SUPPORTED_LANGUAGES
from youtube_factory.research.reports import ResearchReport

WORDS_PER_MINUTE = {"en": 150, "hi": 140, "gu": 140}


class Scene(BaseModel):
    id: str
    narration: str
    visual_direction: str = ""
    narration_direction: str = "documentary, natural pace"
    claim_refs: list[str] = Field(default_factory=list)


class Script(BaseModel):
    topic_slug: str
    language: str
    fmt: str  # "shorts" | "long_form"
    title: str
    hook: str
    intro: str
    scenes: list[Scene] = Field(default_factory=list)
    ending: str = ""
    cta: str = ""
    sources: list[str] = Field(default_factory=list)
    estimated_duration_seconds: float = 0.0
    provider: str = "unknown"
    humanized: bool = False
    humanizer_version: str = ""

    def word_count(self) -> int:
        parts = [self.hook, self.intro, self.ending] + [s.narration for s in self.scenes]
        return sum(len(p.split()) for p in parts)

    def estimate_duration(self) -> float:
        wpm = WORDS_PER_MINUTE.get(self.language, 140)
        return round(self.word_count() / wpm * 60, 1) if self.word_count() else 0.0

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            "",
            f"- topic: `{self.topic_slug}`  language: `{self.language}`  format: `{self.fmt}`",
            f"- provider: `{self.provider}`  estimated_duration_seconds: {self.estimated_duration_seconds}",
            "",
            "## Hook", self.hook, "",
            "## Introduction", self.intro, "",
            "## Scenes",
        ]
        for scene in self.scenes:
            lines += [
                f"### Scene {scene.id}",
                scene.narration,
                f"- visual: {scene.visual_direction}",
                f"- narration: {scene.narration_direction}",
                f"- claims: {', '.join(scene.claim_refs) or '-'}",
                "",
            ]
        lines += ["## Ending", self.ending, ""]
        if self.cta:
            lines += ["## Call to action", self.cta, ""]
        lines += ["## Sources"] + [f"- {u}" for u in self.sources]
        return "\n".join(lines) + "\n"


def validate_script(script: Script, allowed_claim_ids: set[str]) -> Script:
    issues: list[str] = []
    if script.language not in SUPPORTED_LANGUAGES:
        issues.append(f"unsupported language: {script.language}")
    if script.fmt not in ("shorts", "long_form"):
        issues.append(f"unsupported format: {script.fmt}")
    if not script.title.strip():
        issues.append("title is empty")
    if not script.hook.strip():
        issues.append("hook is empty")
    if not script.scenes:
        issues.append("script has no scenes")
    if not script.sources:
        issues.append("script cites no sources")
    for scene in script.scenes:
        if not scene.narration.strip():
            issues.append(f"scene {scene.id}: empty narration")
        for ref in scene.claim_refs:
            if ref not in allowed_claim_ids:
                issues.append(f"scene {scene.id}: unknown claim ref {ref}")
    if issues:
        raise ValidationIssue("script invalid: " + "; ".join(issues))
    return script


def choose_format(report: ResearchReport, complexity: float = 0.5) -> str:
    """Shorts-first MVP: simple topics -> Shorts; complex/long research -> long-form."""
    included = [c for c in report.claims if c.include]
    if complexity > 0.7 or len(included) > 8:
        return "long_form"
    return "shorts"
