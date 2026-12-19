"""Topic candidate record stored in Git under content/topics/."""

from __future__ import annotations

from pydantic import BaseModel, Field

from youtube_factory.common.util import slugify, utcnow_iso


class TopicCandidate(BaseModel):
    title: str
    category: str
    slug: str = ""
    discovery_date: str = Field(default_factory=utcnow_iso)
    sources: list[str] = Field(default_factory=list)
    signals: dict[str, float] = Field(default_factory=dict)
    suggested_format: str = "shorts"
    language_editions: list[str] = Field(default_factory=lambda: ["en", "hi", "gu"])
    research_status: str = "pending"
    selection_status: str = "candidate"
    score: float | None = None
    score_explanation: list[str] = Field(default_factory=list)

    def model_post_init(self, __context: object, /) -> None:
        if not self.slug:
            self.slug = slugify(self.title)
