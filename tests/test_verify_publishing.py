"""Tests for scripts/verify_publishing.py (httpx.MockTransport, no network)."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from verify_publishing import main


def _set_secrets(monkeypatch) -> None:
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "cid")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN_EN", "rt-en")


def _make_client(videos_items: list[dict], channel_items: list[dict]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            assert request.method == "POST"
            return httpx.Response(200, json={"access_token": "test-access", "expires_in": 3600})
        if request.url.path == "/youtube/v3/videos":
            assert request.method == "GET"
            assert request.headers["Authorization"] == "Bearer test-access"
            assert request.url.params.get("part") == "id,snippet,status,contentDetails"
            return httpx.Response(200, json={"items": videos_items})
        if request.url.path == "/youtube/v3/channels":
            assert request.method == "GET"
            assert request.headers["Authorization"] == "Bearer test-access"
            assert request.url.params.get("mine") == "true"
            return httpx.Response(200, json={"items": channel_items})
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    return httpx.Client(transport=httpx.MockTransport(handler))


def _video_item(video_id: str, channel_id: str) -> dict:
    return {
        "id": video_id,
        "snippet": {
            "title": f"Title of {video_id}",
            "channelId": channel_id,
            "channelTitle": "Some Channel",
            "publishedAt": "2026-01-01T00:00:00Z",
        },
        "status": {
            "privacyStatus": "private",
            "uploadStatus": "processed",
            "processingStatus": "succeeded",
        },
        "contentDetails": {"duration": "PT4M12S"},
    }


def test_happy_path_prints_fields_and_exits_zero(monkeypatch, capsys) -> None:
    _set_secrets(monkeypatch)
    item = _video_item("vid-1", "UCabc")
    client = _make_client([item], [{"id": "UCabc", "snippet": {"title": "My Channel"}}])
    assert main(["--ids", "vid-1"], client=client) == 0
    out = capsys.readouterr().out
    assert "--- video vid-1 ---" in out
    assert "title: Title of vid-1" in out
    assert "channelId: UCabc" in out
    assert "channelTitle: Some Channel" in out
    assert "privacyStatus: private" in out
    assert "uploadStatus: processed" in out
    assert "processingStatus: succeeded" in out
    assert "duration: PT4M12S" in out
    assert "publishedAt: 2026-01-01T00:00:00Z" in out
    assert "expected channel: UCabc (My Channel)" in out


def test_channel_mismatch_returns_one_and_warns(monkeypatch, capsys) -> None:
    _set_secrets(monkeypatch)
    item = _video_item("vid-1", "UCxyz")
    client = _make_client([item], [{"id": "UCabc", "snippet": {"title": "My Channel"}}])
    assert main(["--ids", "vid-1"], client=client) == 1
    out = capsys.readouterr().out
    assert "WARNING: video vid-1 is on channel UCxyz, expected UCabc" in out


def test_empty_items_returns_one(monkeypatch, capsys) -> None:
    _set_secrets(monkeypatch)
    client = _make_client([], [{"id": "UCabc", "snippet": {"title": "My Channel"}}])
    assert main(["--ids", "missing-1"], client=client) == 1
    out = capsys.readouterr().out
    assert "expected channel: UCabc (My Channel)" in out


def test_missing_secrets_returns_two(monkeypatch, capsys) -> None:
    _set_secrets(monkeypatch)
    for name in (
        "YOUTUBE_CLIENT_ID",
        "YOUTUBE_CLIENT_SECRET",
        "YOUTUBE_REFRESH_TOKEN_EN",
        "YOUTUBE_REFRESH_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    assert main(["--ids", "vid-1"], client=client) == 2
    out = capsys.readouterr().out
    assert "BLOCKED" in out
    assert "YOUTUBE_CLIENT_ID" in out
    assert "YOUTUBE_REFRESH_TOKEN_EN" in out
