"""AI provider interface. Implementations must refuse paid models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from youtube_factory.research.reports import ResearchReport
from youtube_factory.scripting.scripts import Script


@dataclass
class CompletionResult:
    data: dict[str, Any]
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)


class AIProvider(Protocol):
    name: str

    def build_script(self, report: ResearchReport, language: str, fmt: str) -> Script:
        """Build one language script from a validated research report."""
        ...

    def complete_json(self, prompt: str) -> CompletionResult:
        """Free-text -> validated JSON object completion."""
        ...
