"""Run the six-sample TTS benchmark (en/hi/gu x male/female) and report honestly.

Usage:
    python scripts/benchmark_tts.py --provider fake
    python scripts/benchmark_tts.py --provider piper

``fake`` exercises the plumbing with the sine-tone TEST DOUBLE ONLY (not a
voice). ``piper`` attempts real Piper voices configured in
``config/tts.yaml``; missing/null voices are recorded as blocked rows.
Either way this script prints a Markdown table, writes ``results.json``
into the workdir, and always exits 0 — a benchmark reports, it does not
crash, and it never invents a successful voice.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from youtube_factory.providers.tts import (
    BenchmarkResult,
    FakeToneTTSProvider,
    PiperTTSProvider,
    VoiceMap,
    results_to_markdown_table,
    run_benchmark,
)

SENTENCES: dict[str, str] = {
    "en": "The river wound through the valley toward the distant sea.",
    "hi": "नदी घाटी से होकर दूर समुद्र की ओर बहती थी।",
    "gu": "નદી ખીણમાંથી પસાર થઈને દૂર સમુદ્ર તરફ વહેતી હતી.",
}

SAMPLE_PLAN: list[tuple[str, str]] = [
    (language, gender)
    for language in ("en", "hi", "gu")
    for gender in ("male", "female")
]

BLOCKED_NO_VOICE = "blocked: no voice configured/benchmarked"


def _blocked_result(
    provider: str, language: str, gender: str, voice: str | None, message: str
) -> BenchmarkResult:
    return BenchmarkResult(
        provider=provider,
        model=provider,
        voice=voice,
        language=language,
        gender=gender,
        success=False,
        generation_seconds=0.0,
        peak_memory_mb=None,
        duration_seconds=0.0,
        audio_valid=False,
        errors=[message],
    )


def _run_fake(workdir: Path) -> list[BenchmarkResult]:
    samples = [
        (language, gender, SENTENCES[language], None)
        for language, gender in SAMPLE_PLAN
    ]
    return run_benchmark(FakeToneTTSProvider(), samples, workdir)


def _run_piper(workdir: Path, voice_dir: Path | None) -> list[BenchmarkResult]:
    try:
        voice_map = VoiceMap.from_config_tts_yaml(REPO_ROOT / "config" / "tts.yaml")
    except Exception as exc:  # noqa: BLE001 - benchmark reports, never crashes
        return [
            _blocked_result("piper", language, gender, None, f"blocked: {exc}")
            for language, gender in SAMPLE_PLAN
        ]

    resolved_voice_dir = (
        voice_dir if voice_dir is not None else workdir / "piper-voices"
    )
    provider = PiperTTSProvider(resolved_voice_dir)

    results: list[BenchmarkResult] = []
    for language, gender in SAMPLE_PLAN:
        voice = voice_map.voice_for(language, gender)
        if not voice:
            results.append(
                _blocked_result("piper", language, gender, None, BLOCKED_NO_VOICE)
            )
            continue
        sample_results = run_benchmark(
            provider,
            [(language, gender, SENTENCES[language], voice)],
            workdir,
        )
        results.extend(sample_results)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workdir",
        type=Path,
        default=Path(".tmp-workspace/tts-benchmark"),
        help="Directory for sample WAVs and results.json",
    )
    parser.add_argument(
        "--provider",
        choices=("fake", "piper"),
        default="fake",
        help="fake = sine-tone test double only; piper = real configured voices",
    )
    parser.add_argument(
        "--voice-dir",
        type=Path,
        default=None,
        help="Piper voice model directory (default: <workdir>/piper-voices)",
    )
    args = parser.parse_args(argv)

    workdir: Path = args.workdir
    workdir.mkdir(parents=True, exist_ok=True)

    if args.provider == "piper":
        results = _run_piper(workdir, args.voice_dir)
    else:
        results = _run_fake(workdir)

    print(results_to_markdown_table(results), end="")
    results_path = workdir / "results.json"
    results_path.write_text(
        json.dumps([asdict(result) for result in results], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {results_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
