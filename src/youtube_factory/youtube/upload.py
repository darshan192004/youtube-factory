"""Resumable YouTube upload. Idempotent via PublishingStore; failures never mark success."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from youtube_factory.common.errors import ProviderUnavailable, StorageError
from youtube_factory.common.logging import redact
from youtube_factory.common.util import utcnow_iso
from youtube_factory.youtube.oauth import TokenSet, refresh_access_token
from youtube_factory.youtube.publishing import PublishingRecord, PublishingStore

UPLOAD_INITIATE_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
DEFAULT_CHUNK_SIZE = 262144  # 256 KiB; Google requires multiples of 256 KiB except the last

_KNOWN_LANGUAGES = ("en", "hi", "gu")
_KNOWN_FORMATS = ("long_form", "shorts")


class _UploadError(Exception):
    """Internal failure carrying a (to-be-scrubbed) message; converted to a failed record."""


def _parse_production_id(production_id: str) -> tuple[str, str, str]:
    """Best-effort ``(slug, language, fmt)`` from ``production_id_for`` output."""
    base = production_id.rsplit("-", 1)[0] if "-" in production_id else production_id
    fmt = ""
    for candidate in _KNOWN_FORMATS:
        suffix = f"-{candidate}"
        if base.endswith(suffix):
            fmt = candidate
            base = base[: -len(suffix)]
            break
    language = ""
    for candidate in _KNOWN_LANGUAGES:
        suffix = f"-{candidate}"
        if base.endswith(suffix):
            language = candidate
            base = base[: -len(suffix)]
            break
    return base, language, fmt


def _error_detail(response: httpx.Response) -> str:
    try:
        payload: Any = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            message = str(err.get("message", "")).strip()
            if message:
                return message[:200]
        for key in ("error_description", "error"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:200]
    return (response.text or "")[:200]


class YouTubeUploader:
    def __init__(
        self,
        client: httpx.Client,
        token_provider: Callable[[], str],
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ):
        self.client = client
        self.token_provider = token_provider
        self.chunk_size = chunk_size if chunk_size and chunk_size > 0 else DEFAULT_CHUNK_SIZE
        self._seen_tokens: set[str] = set()

    # -- helpers ---------------------------------------------------------

    def _token(self) -> str:
        token = self.token_provider()
        if token:
            self._seen_tokens.add(token)
        return token

    def _scrub(self, text: str) -> str:
        out = text
        for token in self._seen_tokens:
            out = out.replace(token, "[REDACTED]")
        return redact(out)

    def _base_record(
        self,
        production_id: str,
        metadata: dict[str, Any],
        privacy: str,
        workflow_run_id: str,
        store: PublishingStore,
    ) -> PublishingRecord:
        existing = store.load(production_id)
        if existing is not None:
            return existing.model_copy(
                update={
                    "privacy": privacy,
                    "workflow_run_id": workflow_run_id or existing.workflow_run_id,
                }
            )
        slug, language, fmt = _parse_production_id(production_id)
        snippet = metadata.get("snippet") if isinstance(metadata, dict) else None
        title = ""
        if isinstance(snippet, dict):
            title = str(snippet.get("title") or "")
            if not slug and snippet.get("tags"):
                tags = [t for t in snippet["tags"] if isinstance(t, str)]
                if tags and language:
                    slug_words = [t for t in tags if t != language]
                    if slug_words:
                        slug = "-".join(slug_words)
            if not language and snippet.get("defaultLanguage"):
                language = str(snippet["defaultLanguage"])
        return PublishingRecord(
            production_id=production_id,
            topic_slug=slug,
            language=language,
            fmt=fmt,
            title=title,
            privacy=privacy,
            workflow_run_id=workflow_run_id,
        )

    def _fail(
        self, store: PublishingStore, record: PublishingRecord, message: str
    ) -> ProviderUnavailable:
        scrubbed = self._scrub(message)
        failed = record.model_copy(
            update={
                "status": "failed",
                "error": scrubbed,
                "youtube_video_id": None,
                "youtube_url": None,
            }
        )
        try:
            store.save(failed)
        except (StorageError, OSError, TypeError, ValueError):
            pass  # never mask the upload failure itself
        return ProviderUnavailable(scrubbed)

    # -- upload ----------------------------------------------------------

    def upload(
        self,
        mp4_path: Path,
        metadata: dict[str, Any],
        production_id: str,
        store: PublishingStore,
        privacy: str = "private",
        workflow_run_id: str = "",
    ) -> PublishingRecord:
        existing = store.load(production_id)
        if existing is not None and existing.youtube_video_id:
            return existing

        record = self._base_record(production_id, metadata, privacy, workflow_run_id, store)
        body: dict[str, Any] = copy.deepcopy(metadata) if isinstance(metadata, dict) else {}
        status_block = body.get("status")
        if not isinstance(status_block, dict):
            status_block = {}
            body["status"] = status_block
        status_block["privacyStatus"] = privacy

        try:
            data = Path(mp4_path).read_bytes()
            processing = record.model_copy(update={"status": "processing", "error": ""})
            try:
                store.save(processing)
            except Exception as e:  # store errors surface as upload failure, not success
                raise _UploadError(f"could not save publishing record: {self._scrub(str(e))}") from e
            record = processing

            initiate_headers = {
                "Authorization": f"Bearer {self._token()}",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(len(data)),
            }
            initiated = self.client.post(
                UPLOAD_INITIATE_URL, json=body, headers=initiate_headers
            )
            if initiated.status_code != 200:
                raise _UploadError(
                    f"upload initiation failed (HTTP {initiated.status_code}): "
                    f"{_error_detail(initiated)}"
                )
            upload_url = initiated.headers.get("Location") or initiated.headers.get("location")
            if not upload_url:
                raise _UploadError("upload initiation failed: missing Location header")

            video_id, channel_id = self._put_chunks(upload_url, data)
        except _UploadError as e:
            raise self._fail(store, record, str(e)) from e
        except Exception as e:  # HTTP/network/OS/token-provider failures alike
            raise self._fail(store, record, self._scrub(str(e)) or type(e).__name__) from e

        completed = record.model_copy(
            update={
                "status": "completed",
                "youtube_video_id": video_id,
                "youtube_url": f"https://youtu.be/{video_id}",
                "channel_id": channel_id,
                "uploaded_at": utcnow_iso(),
                "error": "",
            }
        )
        store.save(completed)
        return completed

    def _put_chunks(self, upload_url: str, data: bytes) -> tuple[str, str]:
        total = len(data)
        if total == 0:
            headers = {
                "Authorization": f"Bearer {self._token()}",
                "Content-Type": "video/mp4",
                "Content-Range": "bytes */0",
                "Content-Length": "0",
            }
            response = self.client.put(upload_url, content=b"", headers=headers)
            return self._final_video_id(response, final=True)
        offset = 0
        while offset < total:
            end = min(offset + self.chunk_size, total) - 1
            chunk = data[offset : end + 1]
            is_final = end == total - 1
            headers = {
                "Authorization": f"Bearer {self._token()}",
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes {offset}-{end}/{total}",
                "Content-Length": str(len(chunk)),
            }
            response = self.client.put(upload_url, content=chunk, headers=headers)
            if is_final:
                return self._final_video_id(response, final=True)
            if response.status_code != 308:
                raise _UploadError(
                    f"chunk upload failed at byte {offset} (HTTP {response.status_code}): "
                    f"{_error_detail(response)}"
                )
            offset = end + 1
        raise _UploadError("upload ended without a final chunk response")  # unreachable

    def _final_video_id(self, response: httpx.Response, *, final: bool) -> tuple[str, str]:
        if response.status_code not in (200, 201):
            raise _UploadError(
                f"final chunk upload failed (HTTP {response.status_code}): "
                f"{_error_detail(response)}"
            )
        try:
            payload: Any = response.json()
        except ValueError as e:
            raise _UploadError("final upload response was not JSON; no video id") from e
        video_id = payload.get("id") if isinstance(payload, dict) else None
        if not video_id:
            raise _UploadError("final upload response missing video id; refusing to mark success")
        snippet = payload.get("snippet") if isinstance(payload, dict) else None
        channel_id = snippet.get("channelId") if isinstance(snippet, dict) else None
        return str(video_id), str(channel_id or "")

    # -- status ----------------------------------------------------------

    def get_video_status(self, video_id: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token()}"}
        try:
            response = self.client.get(
                VIDEOS_URL,
                params={"part": "status,processingDetails", "id": video_id},
                headers=headers,
            )
        except httpx.HTTPError as e:
            raise ProviderUnavailable(
                f"video status request failed: {self._scrub(str(e))}"
            ) from e
        if response.status_code != 200:
            detail = self._scrub(_error_detail(response))
            hint = f": {detail}" if detail else ""
            raise ProviderUnavailable(
                f"video status request failed (HTTP {response.status_code}){hint}"
            )
        try:
            payload: Any = response.json()
        except ValueError as e:
            raise ProviderUnavailable("video status response was not JSON") from e
        if not isinstance(payload, dict):
            raise ProviderUnavailable("video status response was not a JSON object")
        return payload


def make_access_token_provider(
    client: httpx.Client,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> Callable[[], str]:
    """Return a ``token_provider`` that caches and refreshes the access token on expiry."""
    cache: dict[str, TokenSet | None] = {"token": None}

    def provider() -> str:
        current = cache["token"]
        if current is None or current.expired():
            current = refresh_access_token(client, client_id, client_secret, refresh_token)
            cache["token"] = current
        return current.access_token

    return provider


# Alias matching the shorthand name used in planning notes.
access_token_provider = make_access_token_provider
