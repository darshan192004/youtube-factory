"""JSON/YAML/Markdown/CSV text records inside the repo. Media & secrets refused."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

import yaml

from youtube_factory.common.errors import StorageError

MEDIA_SUFFIXES = {".mp4", ".mov", ".wav", ".mp3", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".onnx", ".pt", ".pth"}
SECRET_KEYS = {"api_key", "apikey", "access_token", "refresh_token", "client_secret", "password", "secret", "authorization"}


def _check_no_secrets(data: Any, where: str = "") -> None:
    if isinstance(data, dict):
        for k, v in data.items():
            if str(k).lower() in SECRET_KEYS:
                raise StorageError(f"refusing to store secret-like key '{k}' at {where or '<root>'}")
            _check_no_secrets(v, f"{where}.{k}")
    elif isinstance(data, list):
        for i, item in enumerate(data):
            _check_no_secrets(item, f"{where}[{i}]")


class RecordStore:
    """Writes text records under a repo root; every path confined to the root."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def _path(self, relative: str) -> Path:
        if Path(relative).suffix.lower() in MEDIA_SUFFIXES:
            raise StorageError(f"media files are temporary and must never be stored in Git: {relative}")
        target = (self.root / relative).resolve()
        if self.root not in target.parents and target != self.root:
            raise StorageError(f"path escapes repository root: {relative}")
        return target

    def _write(self, relative: str, content: str) -> Path:
        target = self._path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def write_json(self, relative: str, data: Any) -> Path:
        _check_no_secrets(data)
        return self._write(relative, json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    def write_yaml(self, relative: str, data: Any) -> Path:
        _check_no_secrets(data)
        return self._write(relative, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))

    def write_text(self, relative: str, content: str) -> Path:
        return self._write(relative, content)

    def write_csv(self, relative: str, rows: list[dict[str, Any]]) -> Path:
        _check_no_secrets(rows)
        buf = io.StringIO()
        fields = list(rows[0].keys()) if rows else []
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
        return self._write(relative, buf.getvalue())

    def read_json(self, relative: str) -> Any:
        return json.loads(self._path(relative).read_text(encoding="utf-8"))

    def exists(self, relative: str) -> bool:
        return self._path(relative).exists()
