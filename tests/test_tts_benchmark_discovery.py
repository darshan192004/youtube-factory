"""Offline tests for Piper voice discovery in the TTS benchmark harness.

All HTTP goes through ``httpx.MockTransport`` — no real network and no
real model downloads happen here.
"""

from __future__ import annotations

import httpx
import pytest

from youtube_factory.providers.tts.benchmark import (
    MAX_VOICE_MODEL_BYTES,
    VoiceCandidate,
    discover_voices,
    download_voice,
    ensure_configured_voice_downloaded,
    parse_voice_listing,
)

MB = 1024 * 1024


def _entry(path: str, size: int, entry_type: str = "file") -> dict:
    return {"path": path, "size": size, "type": entry_type}


TREE: list[dict] = [
    _entry("en", 0, entry_type="tree"),
    _entry("en/en_US/lessac/medium/en_US-lessac-medium.onnx", 120 * MB),
    _entry("en/en_US/lessac/medium/en_US-lessac-medium.onnx.json", 5_000),
    _entry("en/en_US/lessac/high/en_US-lessac-high.onnx", 63 * MB),
    _entry("en/en_US/amy/low/en_US-amy-low.onnx", 40 * MB),
    # Same voice name at a path that sorts later: dedupe keeps the smallest.
    _entry("en/en_US/amy/low/nested/en_US-amy-low.onnx", 90 * MB),
    _entry("en/en_US/huge/high/en_US-huge-high.onnx", 250 * MB),
    _entry("de/de_DE/thorsten/high/de_DE-thorsten-high.onnx", 50 * MB),
    _entry("hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx", 80 * MB),
    _entry("en/README.md", 1_000),
    {"path": "en/en_US/lessac/high/en_US-lessac-high.onnx"},  # no size/type
    {"path": 123, "size": 10, "type": "file"},  # malformed path
    "not-a-dict",
]


def test_parse_filters_sorts_and_dedupes_en():
    candidates = parse_voice_listing(TREE, "en")  # type: ignore[arg-type]
    assert [c.name for c in candidates] == [
        "en_US-amy-low",
        "en_US-lessac-high",
        "en_US-lessac-medium",
    ]
    assert [c.size_bytes for c in candidates] == [40 * MB, 63 * MB, 120 * MB]
    assert candidates[0].path == "en/en_US/amy/low/en_US-amy-low.onnx"
    # .onnx.json siblings, non-model files, dirs, wrong language, oversize,
    # and malformed entries are all excluded.
    assert all(c.path.endswith(".onnx") for c in candidates)
    assert all(c.size_bytes <= MAX_VOICE_MODEL_BYTES for c in candidates)


def test_parse_per_language_and_unsupported_language():
    assert [c.name for c in parse_voice_listing(TREE, "hi")] == ["hi_IN-pratham-medium"]
    assert parse_voice_listing(TREE, "gu") == []
    assert parse_voice_listing(TREE, "de") == []
    assert parse_voice_listing(TREE, "fr") == []
    assert parse_voice_listing([], "en") == []


def test_parse_size_boundary():
    tree = [
        _entry(
            "en/en_US/exact/high/en_US-exact-high.onnx",
            MAX_VOICE_MODEL_BYTES,
        ),
        _entry(
            "en/en_US/over/high/en_US-over-high.onnx",
            MAX_VOICE_MODEL_BYTES + 1,
        ),
    ]
    assert [c.name for c in parse_voice_listing(tree, "en")] == ["en_US-exact-high"]


def test_discover_voices_parses_mock_tree():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=tree_payload())

    def tree_payload() -> list[dict]:
        return [
            _entry("en/en_US/lessac/high/en_US-lessac-high.onnx", 63 * MB),
            _entry("en/en_US/lessac/high/en_US-lessac-high.onnx.json", 4_000),
            _entry("hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx", 80 * MB),
        ]

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    candidates = discover_voices("en", client)
    assert candidates == [
        VoiceCandidate(
            name="en_US-lessac-high",
            path="en/en_US/lessac/high/en_US-lessac-high.onnx",
            size_bytes=63 * MB,
        )
    ]
    assert "/api/models/rhasspy/piper-voices/tree/main" in seen["url"]
    assert "recursive=true" in seen["url"]


def test_discover_voices_follows_link_pagination():
    requests_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(str(request.url))
        if "cursor=abc" in str(request.url):
            return httpx.Response(
                200,
                json=[
                    _entry("en/en_US/lessac/medium/en_US-lessac-medium.onnx", 64 * MB),
                ],
            )
        return httpx.Response(
            200,
            json=[_entry("en/en_US/over/high/en_US-over-high.onnx", 63 * MB)],
            headers={
                "link": (
                    '</api/models/rhasspy/piper-voices/tree/main'
                    '?recursive=true&cursor=abc>; rel="next"'
                ),
            },
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    candidates = discover_voices("en", client)
    assert [c.name for c in candidates] == [
        "en_US-over-high",
        "en_US-lessac-medium",
    ]
    assert len(requests_seen) == 2
    assert "cursor=abc" in requests_seen[1]


def test_discover_voices_unsupported_language_makes_no_request():
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no network expected for unsupported language")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    assert discover_voices("de", client) == []


def test_download_voice_writes_model_and_config(tmp_path):
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        if url.endswith(".onnx.json"):
            return httpx.Response(200, content=b'{"audio": {"sample_rate": 22050}}')
        if url.endswith(".onnx"):
            return httpx.Response(200, content=b"dummy-model-bytes")
        return httpx.Response(404, content=b"not found")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    candidate = VoiceCandidate(
        name="en_US-lessac-high",
        path="en/en_US/lessac/high/en_US-lessac-high.onnx",
        size_bytes=63 * MB,
    )
    dest_dir = tmp_path / "nested" / "voices"
    model_path = download_voice(candidate, dest_dir, client)

    assert model_path == dest_dir / "en_US-lessac-high.onnx"
    assert model_path.read_bytes() == b"dummy-model-bytes"
    config_path = dest_dir / "en_US-lessac-high.onnx.json"
    assert config_path.read_bytes() == b'{"audio": {"sample_rate": 22050}}'
    assert any(
        "/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high/"
        "en_US-lessac-high.onnx" in url
        for url in requested
    )
    assert any(url.endswith("en_US-lessac-high.onnx.json") for url in requested)


def test_download_voice_follows_cdn_redirect(tmp_path):
    """HF resolve URLs 302 to a CDN; downloads must follow the redirect."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://cdn.example/"):
            if url.endswith(".onnx.json"):
                return httpx.Response(200, content=b'{"audio": {"sample_rate": 22050}}')
            return httpx.Response(200, content=b"redirected-model-bytes")
        filename = url.rsplit("/", 1)[-1]
        return httpx.Response(
            302, headers={"location": f"https://cdn.example/{filename}"}
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    candidate = VoiceCandidate(
        name="en_US-lessac-medium",
        path="en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        size_bytes=64 * MB,
    )
    model_path = download_voice(candidate, tmp_path / "voices", client)
    assert model_path.read_bytes() == b"redirected-model-bytes"
    config_path = tmp_path / "voices" / "en_US-lessac-medium.onnx.json"
    assert config_path.read_bytes() == b'{"audio": {"sample_rate": 22050}}'


def test_download_voice_http_error_propagates(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, content=b"missing")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    candidate = VoiceCandidate(
        name="gu-test-medium",
        path="gu/gu_IN/test/medium/gu-test-medium.onnx",
        size_bytes=10 * MB,
    )
    with pytest.raises(httpx.HTTPStatusError):
        download_voice(candidate, tmp_path / "voices", client)


def test_ensure_configured_voice_downloads_when_model_absent(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith(".onnx.json"):
            return httpx.Response(200, content=b'{"audio": {"sample_rate": 22050}}')
        if url.endswith(".onnx"):
            return httpx.Response(200, content=b"dummy-model-bytes")
        if "tree/main" in url:
            return httpx.Response(
                200,
                json=[
                    _entry("en/en_US/lessac/medium/en_US-lessac-medium.onnx", 63 * MB),
                    _entry(
                        "en/en_US/lessac/medium/en_US-lessac-medium.onnx.json", 4_000
                    ),
                ],
            )
        return httpx.Response(404, content=b"not found")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    dest = tmp_path / "voices"
    model_path = ensure_configured_voice_downloaded(
        "en_US-lessac-medium", "en", dest, client
    )
    assert model_path == dest / "en_US-lessac-medium.onnx"
    assert model_path.read_bytes() == b"dummy-model-bytes"
    assert (dest / "en_US-lessac-medium.onnx.json").exists()


def test_ensure_configured_voice_noop_when_model_present(tmp_path):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        raise AssertionError("no network expected when model already present")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    dest = tmp_path / "voices"
    dest.mkdir()
    (dest / "en_US-lessac-medium.onnx").write_bytes(b"already-there")
    model_path = ensure_configured_voice_downloaded(
        "en_US-lessac-medium", "en", dest, client
    )
    assert model_path == dest / "en_US-lessac-medium.onnx"
    assert model_path.read_bytes() == b"already-there"
    assert calls == []


def test_ensure_configured_voice_raises_when_not_in_tree(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if "tree/main" in str(request.url):
            return httpx.Response(200, json=[])
        return httpx.Response(404, content=b"missing")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://huggingface.co"
    )
    with pytest.raises(RuntimeError, match="configured voice"):
        ensure_configured_voice_downloaded(
            "en_US-nonexistent-medium", "en", tmp_path / "voices", client
        )
