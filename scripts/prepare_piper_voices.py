"""Prepare Piper voice model files for production rendering.

Downloads the *configured* Piper voices from ``config/tts.yaml`` into a
voice directory so ``--provider piper`` rendering works on a fresh runner
(runners have no cached model files; the config only names the voice).

Usage:
    python scripts/prepare_piper_voices.py [--voice-dir .tmp-workspace/piper-voices]

Exits 0 when every configured voice is present (downloaded or already
there), 2 when a configured voice cannot be obtained (the caller should
stop rather than render a silent video). Languages with no configured
voice (hi/gu) are reported as skipped/blocked but do not fail the run.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import httpx

from youtube_factory.common.logging import configure_logging
from youtube_factory.providers.tts.base import VoiceMap
from youtube_factory.providers.tts.benchmark import (
    ensure_configured_voice_downloaded,
)

logger = configure_logging()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--voice-dir",
        type=Path,
        default=REPO_ROOT / ".tmp-workspace" / "piper-voices",
        help="Directory to download configured Piper .onnx models into",
    )
    args = parser.parse_args(argv)

    voice_map = VoiceMap.from_config_tts_yaml(REPO_ROOT / "config" / "tts.yaml")
    languages = ("en", "hi", "gu")
    configured: list[tuple[str, str, str]] = []  # (language, gender, voice)
    for language in languages:
        for gender in ("male", "female"):
            voice = voice_map.voice_for(language, gender)
            if voice:
                configured.append((language, gender, voice))

    if not configured:
        logger.info("no configured piper voices (config/tts.yaml voices all null); nothing to download")
        return 0

    args.voice_dir.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    with httpx.Client(timeout=30) as client:
        for language, gender, voice in configured:
            try:
                model_path = ensure_configured_voice_downloaded(
                    voice, language, args.voice_dir, client
                )
                logger.info("ready %s/%s voice=%s model=%s", language, gender, voice, model_path)
            except Exception as exc:  # noqa: BLE001 - report and stop, never silent-render
                message = f"voice unavailable for {language}/{gender} ({voice}): {exc}"
                logger.error(message)
                failures.append(message)

    if failures:
        logger.error("BLOCKED: %d configured piper voice(s) unavailable", len(failures))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
