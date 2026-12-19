"""Real-script generation for production (OpenRouter free models only).

Bridges a validated research report into per-language publishable scripts:
loads config/ai.yaml, checks for OPENROUTER_API_KEY, builds scripts through an
AI provider, validates each against the report's claim ledger, and saves JSON
+ Markdown under content/scripts/<lang>/<slug>.{json,md}.

Contract: the provider's build_script() must return a *humanized* Script —
OpenRouterProvider.build_script already runs humanize_script internally, so
this module does not re-wrap. Without a key (or with a non-openrouter config)
this module refuses to fabricate mock content: callers decide whether to fall
back to existing saved scripts or abort.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from youtube_factory.common.errors import ValidationIssue
from youtube_factory.providers.ai.openrouter import OpenRouterProvider
from youtube_factory.research.reports import ResearchReport
from youtube_factory.scripting.scripts import Script, choose_format, validate_script
from youtube_factory.storage.records import RecordStore

logger = logging.getLogger(__name__)

MOCK_DEFAULT = {"provider": "mock", "models": []}


def load_ai_config(path: Path = Path("config/ai.yaml")) -> dict[str, Any]:
    """Read config/ai.yaml; a missing file means "mock" (offline default).

    A present-but-malformed file raises ValidationIssue instead of silently
    falling back — a wrong ai.yaml must not look like an offline run.
    """
    if not path.exists():
        logger.info("ai config %s not found; defaulting to mock provider", path)
        return dict(MOCK_DEFAULT)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = data.get("ai") if isinstance(data, dict) else None
    if not isinstance(cfg, dict):
        raise ValidationIssue(f"{path}: 'ai:' key missing or not a mapping")
    provider = str(cfg.get("provider", "mock"))
    models = cfg.get("models") or []
    if provider == "openrouter" and not isinstance(models, list):
        raise ValidationIssue(f"{path}: ai.models must be a list of ':free' model ids")
    return {"provider": provider, "models": models}


def has_ai_key() -> bool:
    """True when OPENROUTER_API_KEY is set and non-empty."""
    return bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


def _default_provider(cfg: dict[str, Any]) -> OpenRouterProvider:
    # OpenRouterProvider's constructor is the real guard: it rejects any model
    # id that does not end in ":free" (PaidServiceBlocked) and any missing key
    # (ProviderUnavailable). Messages never contain the key.
    return OpenRouterProvider(
        api_key=os.environ["OPENROUTER_API_KEY"],
        models=list(cfg.get("models") or []),
    )


def generate_scripts_for_topic(
    store: RecordStore,
    root: Path,
    slug: str,
    languages: list[str],
    fmt: str | None = None,
    config_path: Path = Path("config/ai.yaml"),
    provider_factory: Callable[[], Any] | None = None,
) -> list[Script]:
    """Write real AI scripts for one researched topic, or refuse loudly.

    Raises ValidationIssue when the research report is missing or when real
    generation is impossible (no OPENROUTER_API_KEY / ai.provider != openrouter);
    callers must NOT fall back to mock content silently.

    provider_factory is a test seam: when given, it is used instead of the
    OPENROUTER_API_KEY + config path (offline tests inject a stub AIProvider).
    """
    cfg = load_ai_config(config_path)
    report_path = root / "content" / "research" / f"{slug}.json"
    if not report_path.exists():
        raise ValidationIssue(
            f"missing research report for topic '{slug}' (expected {report_path})"
        )
    report = ResearchReport.model_validate(
        json.loads(report_path.read_text(encoding="utf-8"))
    )

    if provider_factory is not None:
        provider = provider_factory()
    elif has_ai_key() and cfg.get("provider") == "openrouter":
        provider = _default_provider(cfg)
    else:
        raise ValidationIssue(
            "OPENROUTER_API_KEY not set (or ai.provider != openrouter); "
            "cannot generate real scripts — existing content/scripts preserved; "
            "run with a key to refresh"
        )

    allowed_claim_ids = report.included_claim_ids()
    included_count = len([c for c in report.claims if c.include])
    resolved_fmt = fmt or choose_format(report, complexity=included_count / 12)
    logger.info(
        "generating scripts topic=%s languages=%s fmt=%s provider=%s "
        "(build_script humanizes)",
        slug, ",".join(languages), resolved_fmt, provider.name,
    )

    scripts: list[Script] = []
    try:
        for language in languages:
            script = provider.build_script(report, language=language, fmt=resolved_fmt)
            validate_script(script, allowed_claim_ids=allowed_claim_ids)
            json_path = store.write_json(
                f"content/scripts/{language}/{slug}.json", script.model_dump()
            )
            md_path = store.write_text(
                f"content/scripts/{language}/{slug}.md", script.to_markdown()
            )
            logger.info(
                "saved script language=%s slug=%s json=%s md=%s humanized=%s",
                language, slug, json_path, md_path, script.humanized,
            )
            scripts.append(script)
    finally:
        close = getattr(provider, "close", None)
        if callable(close):
            close()
    return scripts
