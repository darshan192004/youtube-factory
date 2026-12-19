"""Temporary media workspace on the runner; removed on success AND failure."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import TracebackType


class TemporaryWorkspace:
    """Context manager creating `base` and recursively deleting it on exit.

    Refuses to delete anything outside its own resolved base path.
    """

    def __init__(self, base: str | Path):
        self.base = Path(base).resolve()

    def __enter__(self) -> Path:
        self.base.mkdir(parents=True, exist_ok=True)
        return self.base

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        if self.base.exists():
            resolved = self.base.resolve()
            if resolved.parent == self.base.parent and resolved.name == self.base.name:
                shutil.rmtree(resolved, ignore_errors=True)
