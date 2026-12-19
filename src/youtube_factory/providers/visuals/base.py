"""Visual provider interface."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from youtube_factory.scripting.scripts import Scene


class VisualProvider(Protocol):
    """Render one script scene to a still PNG."""

    name: str

    def render_scene(
        self, scene: Scene, language: str, out_png: Path, size: tuple[int, int]
    ) -> Path:
        """Render ``scene`` at ``size`` (width, height) to ``out_png``."""
        ...
