from youtube_factory.pipeline import run_synthetic_pipeline
from youtube_factory.storage.records import RecordStore


def test_synthetic_pipeline_writes_all_language_scripts_and_records(tmp_path):
    store = RecordStore(tmp_path)
    summary = run_synthetic_pipeline(store)
    assert summary["topic"] == "why-the-sky-is-blue"
    assert summary["languages"] == ["en", "gu", "hi"] or summary["languages"] == ["en", "hi", "gu"]
    for lang in ("en", "hi", "gu"):
        assert store.exists(f"content/scripts/{lang}/why-the-sky-is-blue.md")
        assert store.exists(f"content/scripts/{lang}/why-the-sky-is-blue.json")
    assert store.exists("content/research/why-the-sky-is-blue.json")
    assert store.exists("content/topics/why-the-sky-is-blue.json")
    assert summary["format"] in ("shorts", "long_form")


def test_synthetic_pipeline_is_idempotent(tmp_path):
    store = RecordStore(tmp_path)
    first = run_synthetic_pipeline(store)
    second = run_synthetic_pipeline(store)
    assert first == second
