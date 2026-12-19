"""Publishing records + idempotency (Git text records via RecordStore)."""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import BaseModel

from youtube_factory.storage.records import RecordStore


class PublishingRecord(BaseModel):
    production_id: str
    topic_slug: str = ""
    language: str = ""
    fmt: str = ""
    title: str = ""
    privacy: str = "private"
    youtube_video_id: str | None = None
    youtube_url: str | None = None
    channel_id: str = ""
    status: str = "pending"
    workflow_run_id: str = ""
    uploaded_at: str | None = None
    error: str = ""


def production_id_for(topic_slug: str, language: str, fmt: str, file_bytes: bytes) -> str:
    """Stable id: ``{slug}-{lang}-{fmt}-{sha256(bytes)[:12]}``."""
    digest = hashlib.sha256(file_bytes).hexdigest()[:12]
    return f"{topic_slug}-{language}-{fmt}-{digest}"


class PublishingStore:
    """Load/save :class:`PublishingRecord` JSON under ``records/publishing/``."""

    def __init__(self, store: RecordStore):
        self.store = store

    def path_for(self, production_id: str) -> str:
        return f"records/publishing/{production_id}.json"

    def load(self, production_id: str) -> PublishingRecord | None:
        path = self.path_for(production_id)
        if not self.store.exists(path):
            return None
        try:
            data: Any = self.store.read_json(path)
        except FileNotFoundError:
            return None
        return PublishingRecord.model_validate(data)

    def save(self, record: PublishingRecord) -> PublishingRecord:
        self.store.write_json(self.path_for(record.production_id), record.model_dump(mode="json"))
        return record

    def already_published(self, production_id: str) -> bool:
        record = self.load(production_id)
        return bool(record and record.youtube_video_id)

    def record_upload(
        self,
        production_id: str | PublishingRecord,
        topic_slug: str = "",
        language: str = "",
        fmt: str = "",
        title: str = "",
        privacy: str = "private",
        youtube_video_id: str | None = None,
        youtube_url: str | None = None,
        channel_id: str = "",
        status: str = "completed",
        workflow_run_id: str = "",
        uploaded_at: str | None = None,
        error: str = "",
        **extra: Any,
    ) -> PublishingRecord:
        """Convenience: build (or pass through) a record and persist it."""
        if isinstance(production_id, PublishingRecord):
            return self.save(production_id)
        if "video_id" in extra:
            youtube_video_id = extra.pop("video_id") or youtube_video_id
        if "url" in extra:
            youtube_url = extra.pop("url") or youtube_url
        if extra:
            raise TypeError(f"record_upload got unexpected keyword(s): {', '.join(sorted(extra))}")
        record = PublishingRecord(
            production_id=production_id,
            topic_slug=topic_slug,
            language=language,
            fmt=fmt,
            title=title,
            privacy=privacy,
            youtube_video_id=youtube_video_id,
            youtube_url=youtube_url,
            channel_id=channel_id,
            status=status,
            workflow_run_id=workflow_run_id,
            uploaded_at=uploaded_at,
            error=error,
        )
        return self.save(record)
