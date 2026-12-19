import pytest

from youtube_factory.common.errors import ConfigError
from youtube_factory.config.settings import load_settings


def test_default_config_loads_and_is_zero_cost():
    s = load_settings("config")
    assert s.budget.allow_paid_services is False
    assert s.budget.allow_paid_fallbacks is False
    assert s.budget.stop_on_quota_exhaustion is True
    assert s.storage.backend == "git_repository"
    assert s.storage.database_enabled is False
    assert s.storage.store_video_permanently is False
    assert s.publishing.enabled is False
    assert s.publishing.initial_privacy == "private"
    assert s.publishing.automatic_publication is False
    assert s.languages.enabled_languages() == ["en", "hi", "gu"]
    assert s.content.minimum_topic_score == 70


def test_paid_service_flag_is_rejected(tmp_path):
    import shutil
    from pathlib import Path

    src = Path("config")
    for f in src.glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    text = (tmp_path / "settings.yaml").read_text(encoding="utf-8")
    (tmp_path / "settings.yaml").write_text(
        text.replace("allow_paid_services: false", "allow_paid_services: true"),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_settings(str(tmp_path))


def test_permanent_video_storage_is_rejected(tmp_path):
    import shutil
    from pathlib import Path

    for f in Path("config").glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    text = (tmp_path / "settings.yaml").read_text(encoding="utf-8")
    (tmp_path / "settings.yaml").write_text(
        text.replace("store_video_permanently: false", "store_video_permanently: true"),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_settings(str(tmp_path))


def test_unknown_language_is_rejected(tmp_path):
    import shutil
    from pathlib import Path

    for f in Path("config").glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    text = (tmp_path / "languages.yaml").read_text(encoding="utf-8")
    (tmp_path / "languages.yaml").write_text(text + "\n  xx:\n    enabled: true\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(str(tmp_path))
