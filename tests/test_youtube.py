"""YouTube lane tests: OAuth (MockTransport), metadata, publishing store, resumable upload."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.scripting.scripts import Script
from youtube_factory.storage.records import RecordStore
from youtube_factory.youtube import (
    SCOPES,
    PublishingRecord,
    PublishingStore,
    TokenSet,
    YouTubeUploader,
    build_authorization_url,
    build_upload_metadata,
    exchange_code,
    production_id_for,
    refresh_access_token,
)
from youtube_factory.youtube.oauth import ANALYTICS_SCOPE


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------- OAuth: URL


def test_build_authorization_url_params():
    url = build_authorization_url(
        "client-123", "http://localhost:8080/", state="xyz-state"
    )
    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    assert parsed.path == "/o/oauth2/v2/auth"
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["client-123"]
    assert qs["redirect_uri"] == ["http://localhost:8080/"]
    assert qs["response_type"] == ["code"]
    assert qs["access_type"] == ["offline"]
    assert qs["prompt"] == ["consent"]
    assert qs["state"] == ["xyz-state"]
    scope_value = qs["scope"][0]
    assert "https://www.googleapis.com/auth/youtube.upload" in scope_value
    assert "https://www.googleapis.com/auth/youtube.readonly" in scope_value
    assert "https://www.googleapis.com/auth/youtube.force-ssl" in scope_value


def test_scopes_constants():
    assert SCOPES == [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/youtube.force-ssl",
    ]
    assert ANALYTICS_SCOPE == "https://www.googleapis.com/auth/yt-analytics.readonly"


def test_build_authorization_url_without_state_omits_state():
    url = build_authorization_url("cid", "http://localhost:8080/")
    qs = parse_qs(urlparse(url).query)
    assert "state" not in qs


# ---------------------------------------------------------------- OAuth: tokens


def test_exchange_code_parses_tokenset_and_sends_form():
    seen: dict[str, list[str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://oauth2.googleapis.com/token"
        assert request.method == "POST"
        seen.update(parse_qs(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "access_token": "test-access-token",
                "refresh_token": "test-refresh",
                "expires_in": 3600,
                "scope": " ".join(SCOPES),
                "token_type": "Bearer",
            },
        )

    client = _client(handler)
    tokens = exchange_code(
        client, "cid", "csecret", "authcode", "http://localhost:8080/"
    )
    assert isinstance(tokens, TokenSet)
    assert tokens.access_token == "test-access-token"
    assert tokens.refresh_token == "test-refresh"
    assert tokens.expires_in == 3600
    assert tokens.scope == " ".join(SCOPES)
    assert seen["grant_type"] == ["authorization_code"]
    assert seen["code"] == ["authcode"]
    assert seen["client_id"] == ["cid"]
    assert seen["client_secret"] == ["csecret"]
    assert seen["redirect_uri"] == ["http://localhost:8080/"]


def test_exchange_code_error_redacts_secret():
    secret = "SUPERSECRETVALUE12345"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": "invalid_grant",
                "error_description": f"bad request client_secret={secret} raw {secret}",
            },
        )

    client = _client(handler)
    with pytest.raises(ProviderUnavailable) as excinfo:
        exchange_code(client, "cid", secret, "code123", "http://localhost:8080/")
    message = str(excinfo.value)
    assert secret not in message
    assert "400" in message


def test_refresh_access_token_parses_and_posts_grant():
    seen: dict[str, list[str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(parse_qs(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "access_token": "refreshed-access-token",
                "expires_in": 3599,
                "scope": " ".join(SCOPES),
                "token_type": "Bearer",
            },
        )

    client = _client(handler)
    tokens = refresh_access_token(client, "cid", "csecret", "old-refresh")
    assert tokens.access_token == "refreshed-access-token"
    assert tokens.refresh_token is None
    assert tokens.expires_in == 3599
    assert seen["grant_type"] == ["refresh_token"]
    assert seen["refresh_token"] == ["old-refresh"]
    assert seen["client_id"] == ["cid"]
    assert seen["client_secret"] == ["csecret"]


def test_refresh_access_token_error_redacts_secrets():
    secret = "REFRESHSECRET999"
    refresh = "REFRESHTOKENVALUE777"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": "invalid_client",
                "error_description": f"secret {secret} refresh_token={refresh}",
            },
        )

    client = _client(handler)
    with pytest.raises(ProviderUnavailable) as excinfo:
        refresh_access_token(client, "cid", secret, refresh)
    message = str(excinfo.value)
    assert secret not in message
    assert refresh not in message


def test_tokenset_expired_helper():
    tokens = TokenSet(
        access_token="a", refresh_token=None, expires_in=3600, scope="s",
        obtained_at=1000.0,
    )
    assert tokens.expired(2000.0) is False
    assert tokens.expired(1000.0 + 3600) is True
    never = TokenSet(access_token="a", refresh_token=None, expires_in=None, scope="s")
    assert never.expired(9999999999.0) is False


# ---------------------------------------------------------------- Metadata


def _script() -> Script:
    return Script(
        topic_slug="why-the-sky-is-blue",
        language="hi",
        fmt="shorts",
        title="T" * 150,
        hook="Hook line here.",
        intro="Intro paragraph.",
        ending="Ending thought.",
        sources=["https://example.org/sky", "https://example.org/light"],
    )


def test_build_upload_metadata_fields_language_and_truncation():
    meta = build_upload_metadata(_script(), privacy="private")
    snippet = meta["snippet"]
    assert len(snippet["title"]) == 100
    assert snippet["title"] == "T" * 100
    assert "Hook line here." in snippet["description"]
    assert "Intro paragraph." in snippet["description"]
    assert "Ending thought." in snippet["description"]
    assert "https://example.org/sky" in snippet["description"]
    assert "https://example.org/light" in snippet["description"]
    assert snippet["categoryId"] == "27"
    assert snippet["defaultLanguage"] == "hi"
    assert snippet["defaultAudioLanguage"] == "hi"
    tags = snippet["tags"]
    for word in ("why", "the", "sky", "is", "blue"):
        assert word in tags
    assert "hi" in tags
    assert meta["status"]["privacyStatus"] == "private"
    assert meta["status"]["selfDeclaredMadeForKids"] is False


def test_build_upload_metadata_privacy_override():
    meta = build_upload_metadata(_script(), privacy="unlisted")
    assert meta["status"]["privacyStatus"] == "unlisted"


# ---------------------------------------------------------------- Production id / store


def test_production_id_stable_and_differs_by_bytes():
    data = b"fake-video-bytes"
    pid1 = production_id_for("why-the-sky-is-blue", "en", "shorts", data)
    pid2 = production_id_for("why-the-sky-is-blue", "en", "shorts", data)
    assert pid1 == pid2
    digest = hashlib.sha256(data).hexdigest()[:12]
    assert pid1 == f"why-the-sky-is-blue-en-shorts-{digest}"
    other = production_id_for("why-the-sky-is-blue", "en", "shorts", b"other-bytes")
    assert other != pid1
    assert other.endswith(hashlib.sha256(b"other-bytes").hexdigest()[:12])


def test_publishing_store_save_load_and_already_published(tmp_path: Path):
    store = PublishingStore(RecordStore(tmp_path))
    pid = production_id_for("topic-a", "en", "shorts", b"bytes-a")
    assert store.path_for(pid) == f"records/publishing/{pid}.json"
    assert store.load(pid) is None
    assert store.already_published(pid) is False

    record = PublishingRecord(
        production_id=pid, topic_slug="topic-a", language="en", fmt="shorts",
        title="Topic A", privacy="private", status="pending",
    )
    store.save(record)
    loaded = store.load(pid)
    assert loaded is not None
    assert loaded.production_id == pid
    assert loaded.topic_slug == "topic-a"
    assert loaded.language == "en"
    assert loaded.fmt == "shorts"
    assert loaded.title == "Topic A"
    assert loaded.youtube_video_id is None
    assert store.already_published(pid) is False

    done = loaded.model_copy(update={
        "status": "completed",
        "youtube_video_id": "vid-abc",
        "youtube_url": "https://youtu.be/vid-abc",
    })
    store.save(done)
    assert store.already_published(pid) is True
    reloaded = store.load(pid)
    assert reloaded is not None
    assert reloaded.youtube_video_id == "vid-abc"
    # on disk as JSON text under tmp root, not in-memory only
    on_disk = json.loads((tmp_path / store.path_for(pid)).read_text(encoding="utf-8"))
    assert on_disk["production_id"] == pid
    assert on_disk["status"] == "completed"


def test_publishing_store_record_upload_convenience(tmp_path: Path):
    store = PublishingStore(RecordStore(tmp_path))
    record = store.record_upload(
        "pid-1", topic_slug="topic-a", language="gu", fmt="long_form",
        title="Topic A", youtube_video_id="vid-1",
        youtube_url="https://youtu.be/vid-1", status="completed",
    )
    assert record.youtube_video_id == "vid-1"
    assert store.already_published("pid-1") is True
    assert store.load("pid-1") is not None


# ---------------------------------------------------------------- Uploader


def _write_mp4(tmp_path: Path, data: bytes = b"0123456789" * 2 + b"12345") -> Path:
    path = tmp_path / "video.mp4"
    path.write_bytes(data)
    return path


UPLOAD_URL = "https://upload.example.test/session/abc123"


def test_uploader_happy_path_multi_chunk(tmp_path: Path):
    data = b"0123456789" * 2 + b"12345"  # 25 bytes
    mp4 = _write_mp4(tmp_path, data)
    requests_seen: list[httpx.Request] = []
    put_ranges: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.method == "POST":
            assert "uploadType=resumable" in str(request.url)
            assert request.headers["X-Upload-Content-Type"] == "video/mp4"
            assert request.headers["X-Upload-Content-Length"] == str(len(data))
            body = json.loads(request.content.decode("utf-8"))
            assert body["snippet"]["title"]
            assert body["status"]["privacyStatus"] == "private"
            return httpx.Response(200, headers={"Location": UPLOAD_URL})
        assert request.method == "PUT"
        assert str(request.url) == UPLOAD_URL
        put_ranges.append(request.headers["Content-Range"])
        is_final = request.headers["Content-Range"].endswith(f"/{len(data)}") and (
            int(request.headers["Content-Range"].split(" ")[1].split("-")[1].split("/")[0])
            == len(data) - 1
        )
        if is_final:
            return httpx.Response(200, json={"id": "vid-happy", "kind": "youtube#video"})
        return httpx.Response(308, headers={"Range": "bytes=0-9"})

    store = PublishingStore(RecordStore(tmp_path))
    pid = production_id_for("topic-a", "en", "shorts", data)
    meta = build_upload_metadata(
        Script(topic_slug="topic-a", language="en", fmt="shorts", title="Topic A",
               hook="H", intro="I", ending="E", sources=["https://example.org"]),
        privacy="private",
    )
    uploader = YouTubeUploader(_client(handler), lambda: "test-token", chunk_size=10)
    record = uploader.upload(mp4, meta, pid, store, privacy="private", workflow_run_id="run-1")

    assert record.youtube_video_id == "vid-happy"
    assert record.youtube_url == "https://youtu.be/vid-happy"
    assert record.status == "completed"
    assert record.workflow_run_id == "run-1"
    assert record.uploaded_at
    assert put_ranges == ["bytes 0-9/25", "bytes 10-19/25", "bytes 20-24/25"]
    saved = store.load(pid)
    assert saved is not None
    assert saved.status == "completed"
    assert saved.youtube_video_id == "vid-happy"
    assert saved.youtube_url == "https://youtu.be/vid-happy"
    posts = [r for r in requests_seen if r.method == "POST"]
    assert len(posts) == 1


def test_uploader_already_published_short_circuits(tmp_path: Path):
    hits = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        hits["count"] += 1
        return httpx.Response(500, json={"error": "should not be called"})

    store = PublishingStore(RecordStore(tmp_path))
    pid = production_id_for("topic-a", "en", "shorts", b"bytes")
    store.save(PublishingRecord(
        production_id=pid, topic_slug="topic-a", language="en", fmt="shorts",
        title="Topic A", youtube_video_id="vid-existing",
        youtube_url="https://youtu.be/vid-existing", status="completed",
    ))
    mp4 = _write_mp4(tmp_path, b"bytes")
    uploader = YouTubeUploader(_client(handler), lambda: "test-token", chunk_size=10)
    record = uploader.upload(mp4, {"snippet": {"title": "T"}}, pid, store)
    assert record.youtube_video_id == "vid-existing"
    assert record.status == "completed"
    assert hits["count"] == 0


def test_uploader_chunk_failure_saves_failed_record_and_raises(tmp_path: Path):
    data = b"0123456789" * 2 + b"12345"
    mp4 = _write_mp4(tmp_path, data)
    put_count = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, headers={"Location": UPLOAD_URL})
        put_count["n"] += 1
        if put_count["n"] == 1:
            return httpx.Response(308, headers={"Range": "bytes=0-9"})
        return httpx.Response(500, json={"error": {"message": "chunk blew up"}})

    store = PublishingStore(RecordStore(tmp_path))
    pid = production_id_for("topic-a", "en", "shorts", data)
    uploader = YouTubeUploader(_client(handler), lambda: "test-token", chunk_size=10)
    with pytest.raises(ProviderUnavailable):
        uploader.upload(mp4, {"snippet": {"title": "T"}}, pid, store, workflow_run_id="run-9")
    saved = store.load(pid)
    assert saved is not None
    assert saved.status == "failed"
    assert saved.error
    assert "500" in saved.error
    assert saved.youtube_video_id is None
    assert saved.youtube_url is None
    assert saved.workflow_run_id == "run-9"


def test_uploader_initiate_failure_saves_failed_record(tmp_path: Path):
    mp4 = _write_mp4(tmp_path, b"data-bytes")
    store = PublishingStore(RecordStore(tmp_path))
    pid = production_id_for("topic-a", "en", "shorts", b"data-bytes")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "quota exceeded"}})

    uploader = YouTubeUploader(_client(handler), lambda: "test-token", chunk_size=4)
    with pytest.raises(ProviderUnavailable):
        uploader.upload(mp4, {"snippet": {"title": "T"}}, pid, store)
    saved = store.load(pid)
    assert saved is not None
    assert saved.status == "failed"
    assert saved.youtube_video_id is None


def test_uploader_missing_location_header_fails_without_success(tmp_path: Path):
    mp4 = _write_mp4(tmp_path, b"data-bytes")
    store = PublishingStore(RecordStore(tmp_path))
    pid = production_id_for("topic-a", "en", "shorts", b"data-bytes")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    uploader = YouTubeUploader(_client(handler), lambda: "test-token", chunk_size=4)
    with pytest.raises(ProviderUnavailable):
        uploader.upload(mp4, {"snippet": {"title": "T"}}, pid, store)
    saved = store.load(pid)
    assert saved is not None
    assert saved.status == "failed"
    assert saved.youtube_video_id is None


def test_get_video_status_parsing():
    seen_queries: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer test-token"
        seen_queries.append(parse_qs(request.url.query.decode("utf-8")))
        return httpx.Response(200, json={
            "items": [{
                "id": "vid-1",
                "status": {"privacyStatus": "private", "uploadStatus": "processed"},
                "processingDetails": {"processingStatus": "succeeded"},
            }]
        })

    uploader = YouTubeUploader(_client(handler), lambda: "test-token")
    result = uploader.get_video_status("vid-1")
    assert result["items"][0]["id"] == "vid-1"
    assert result["items"][0]["status"]["privacyStatus"] == "private"
    assert result["items"][0]["processingDetails"]["processingStatus"] == "succeeded"
    qs = seen_queries[0]
    assert qs["id"] == ["vid-1"]
    assert "status" in qs["part"][0]
    assert "processingDetails" in qs["part"][0]


def test_get_video_status_http_error_raises_redacted():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"message": "not found token=abc"}})

    uploader = YouTubeUploader(_client(handler), lambda: "test-token")
    with pytest.raises(ProviderUnavailable):
        uploader.get_video_status("missing")
