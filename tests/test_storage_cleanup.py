import pytest

from youtube_factory.cleanup.workspace import TemporaryWorkspace
from youtube_factory.common.errors import StorageError
from youtube_factory.storage.records import RecordStore


def test_store_writes_utf8_json_and_is_searchable(tmp_path):
    store = RecordStore(tmp_path)
    path = store.write_json("content/research/sky.json", {"title": "आकाश", "ok": True})
    assert path.read_text(encoding="utf-8").find("आकाश") >= 0
    assert store.exists("content/research/sky.json")


def test_store_refuses_media_extensions(tmp_path):
    store = RecordStore(tmp_path)
    for rel in ("records/video.mp4", "records/audio.wav", "records/img.png", "records/x.mp3"):
        with pytest.raises(StorageError):
            store.write_text(rel, "nope")


def test_store_refuses_secret_like_keys(tmp_path):
    store = RecordStore(tmp_path)
    with pytest.raises(StorageError):
        store.write_json("records/bad.json", {"refresh_token": "abc"})
    with pytest.raises(StorageError):
        store.write_json("records/bad2.json", {"nested": {"api_key": "abc"}})


def test_store_refuses_path_traversal(tmp_path):
    store = RecordStore(tmp_path)
    with pytest.raises(StorageError):
        store.write_text("../escape.md", "nope")


def test_workspace_cleans_up_on_success_and_failure(tmp_path):
    base = tmp_path / "ws"
    with TemporaryWorkspace(base) as ws:
        (ws / "clip.mp4").write_bytes(b"x")
        assert ws.exists()
    assert not base.exists()

    with pytest.raises(RuntimeError), TemporaryWorkspace(base) as ws:
        (ws / "clip.mp4").write_bytes(b"x")
        raise RuntimeError("boom")
    assert not base.exists()
