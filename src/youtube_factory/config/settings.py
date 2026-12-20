"""Load config/*.yaml into validated models. Zero-cost violations raise ConfigError."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from youtube_factory.common.errors import ConfigError

SUPPORTED_LANGUAGES = ("en", "hi", "gu")


class Project(BaseModel):
    name: str = "youtube-factory"
    timezone: str = "Asia/Kolkata"
    default_languages: list[str] = Field(default_factory=lambda: ["en", "hi", "gu"])


class Budget(BaseModel):
    mode: str = "zero_cost_only"
    allow_paid_services: bool = False
    allow_paid_fallbacks: bool = False
    stop_on_quota_exhaustion: bool = True

    @model_validator(mode="after")
    def _zero_cost_only(self) -> Budget:
        if self.mode != "zero_cost_only":
            raise ValueError("budget.mode must be zero_cost_only")
        if self.allow_paid_services:
            raise ValueError("allow_paid_services must be false (zero-cost policy)")
        if self.allow_paid_fallbacks:
            raise ValueError("allow_paid_fallbacks must be false (zero-cost policy)")
        if not self.stop_on_quota_exhaustion:
            raise ValueError("stop_on_quota_exhaustion must be true")
        return self


class Storage(BaseModel):
    backend: str = "git_repository"
    database_enabled: bool = False
    object_storage_enabled: bool = False
    store_video_permanently: bool = False
    store_audio_permanently: bool = False
    store_images_permanently: bool = False
    commit_scripts: bool = True
    commit_research: bool = True
    commit_metadata: bool = True
    commit_publishing_records: bool = True
    commit_analytics: bool = True

    @model_validator(mode="after")
    def _git_only(self) -> Storage:
        if self.backend != "git_repository":
            raise ValueError("storage.backend must be git_repository")
        for flag in ("database_enabled", "object_storage_enabled", "store_video_permanently",
                     "store_audio_permanently", "store_images_permanently"):
            if getattr(self, flag):
                raise ValueError(f"storage.{flag} must be false (Git text records only)")
        return self


class Content(BaseModel):
    documentary_style: bool = True
    shorts_enabled: bool = True
    long_form_enabled: bool = True
    long_form_min_minutes: int = 5
    target_long_form_minutes: int = 7
    shorts_max_seconds: int = 60
    minimum_topic_score: float = 70

    @model_validator(mode="after")
    def _ranges(self) -> Content:
        if not 0 <= self.minimum_topic_score <= 100:
            raise ValueError("minimum_topic_score must be 0-100")
        if self.shorts_max_seconds > 60:
            raise ValueError("shorts_max_seconds must be <= 60")
        if self.long_form_min_minutes < 5:
            raise ValueError("long_form_min_minutes must be >= 5")
        return self


class Publishing(BaseModel):
    enabled: bool = False
    initial_privacy: str = "private"
    automatic_publication: bool = False
    require_quality_check: bool = True
    upload_all_languages: bool = True

    @model_validator(mode="after")
    def _safe_defaults(self) -> Publishing:
        if self.initial_privacy not in ("private", "unlisted", "public", "scheduled"):
            raise ValueError("initial_privacy invalid")
        if self.automatic_publication and self.initial_privacy == "public":
            raise ValueError("automatic_publication to public requires explicit review in config")
        return self


class Cleanup(BaseModel):
    enabled: bool = True
    cleanup_on_success: bool = True
    cleanup_on_failure: bool = True
    upload_workflow_artifacts: bool = False
    keep_model_cache: bool = False

    @model_validator(mode="after")
    def _must_clean(self) -> Cleanup:
        if self.upload_workflow_artifacts:
            raise ValueError("upload_workflow_artifacts must be false (media never stored)")
        return self


class LanguageConfig(BaseModel):
    enabled: bool = True
    name: str = ""
    words_per_minute: int = 140


class Languages(BaseModel):
    languages: dict[str, LanguageConfig] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _only_supported(self) -> Languages:
        bad = set(self.languages) - set(SUPPORTED_LANGUAGES)
        if bad:
            raise ValueError(f"unsupported language(s): {sorted(bad)}; supported: {list(SUPPORTED_LANGUAGES)}")
        return self

    def enabled_languages(self) -> list[str]:
        return [code for code in SUPPORTED_LANGUAGES if self.languages.get(code, LanguageConfig()).enabled]

    def select(self, requested: list[str]) -> list[str]:
        """Enabled languages restricted to ``requested`` (empty = all enabled).

        Raises ``ValueError`` for unsupported or disabled codes so a run can
        fail loudly instead of silently dropping a language.
        """
        enabled = self.enabled_languages()
        if not requested:
            return enabled
        unsupported = [c for c in requested if c not in SUPPORTED_LANGUAGES]
        if unsupported:
            raise ValueError(
                f"unsupported language(s): {unsupported}; supported: {list(SUPPORTED_LANGUAGES)}"
            )
        disabled = [c for c in requested if c not in enabled]
        if disabled:
            raise ValueError(
                f"language(s) not enabled in config/languages.yaml: {disabled}"
            )
        return [c for c in enabled if c in requested]


class Topics(BaseModel):
    categories: list[str] = Field(default_factory=list)
    daily_topic_count: int = 1
    weekly_production_count: int = 7
    duplicate_avoidance_days: int = 90
    duplicate_similarity_threshold: float = 0.8
    preferred_format: str = "shorts"
    rss_feeds: list[str] = Field(default_factory=list)
    wikipedia: dict[str, Any] = Field(default_factory=dict)


class Settings(BaseModel):
    project: Project = Field(default_factory=Project)
    budget: Budget = Field(default_factory=Budget)
    storage: Storage = Field(default_factory=Storage)
    content: Content = Field(default_factory=Content)
    publishing: Publishing = Field(default_factory=Publishing)
    cleanup: Cleanup = Field(default_factory=Cleanup)
    languages: Languages = Field(default_factory=Languages)
    topics: Topics = Field(default_factory=Topics)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: top-level YAML must be a mapping")
    return data


def load_settings(config_dir: str | Path = "config") -> Settings:
    base = Path(config_dir)
    raw: dict[str, Any] = _read_yaml(base / "settings.yaml")
    raw["languages"] = _read_yaml(base / "languages.yaml")
    raw["topics"] = _read_yaml(base / "topics.yaml")
    try:
        return Settings.model_validate(raw)
    except ValidationError as e:
        raise ConfigError(f"invalid configuration: {e}") from e
