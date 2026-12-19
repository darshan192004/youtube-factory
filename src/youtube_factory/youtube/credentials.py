"""Per-language YouTube credentials resolution (three channels: en/hi/gu).

One Google Cloud OAuth client (id+secret) is shared. Each language channel
(its own Brand Account channel) has its own refresh token, obtained by
authorizing that channel separately (`scripts/authorize_youtube.py
--language hi` etc.):

- YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET  (shared)
- YOUTUBE_REFRESH_TOKEN_EN / _HI / _GU        (per channel)
- YOUTUBE_REFRESH_TOKEN                       (legacy fallback = English)

Optional per-language channel verification:
- YOUTUBE_CHANNEL_ID_EN / _HI / _GU           (expected channel ids)
"""

from __future__ import annotations

import os
from collections.abc import Mapping

SUPPORTED = ("en", "hi", "gu")


def _norm(language: str) -> str:
    lang = language.lower()
    if lang not in SUPPORTED:
        raise ValueError(f"unsupported language: {language}")
    return lang


def refresh_token_env_name(language: str) -> str:
    return f"YOUTUBE_REFRESH_TOKEN_{_norm(language).upper()}"


def refresh_token_for(language: str, env: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if env is None else env
    lang = _norm(language)
    token = env.get(refresh_token_env_name(lang), "").strip()
    if token:
        return token
    if lang == "en":
        legacy = env.get("YOUTUBE_REFRESH_TOKEN", "").strip()
        return legacy or None
    return None


def expected_channel_id(language: str, env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    return env.get(f"YOUTUBE_CHANNEL_ID_{_norm(language).upper()}", "").strip()


def missing_secrets(language: str, env: Mapping[str, str] | None = None) -> list[str]:
    env = os.environ if env is None else env
    missing: list[str] = []
    if not env.get("YOUTUBE_CLIENT_ID", "").strip():
        missing.append("YOUTUBE_CLIENT_ID")
    if not env.get("YOUTUBE_CLIENT_SECRET", "").strip():
        missing.append("YOUTUBE_CLIENT_SECRET")
    if not refresh_token_for(language, env):
        missing.append(refresh_token_env_name(language))
    return missing
