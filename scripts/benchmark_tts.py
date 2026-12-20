"""Run the six-sample TTS benchmark (en/hi/gu x male/female) and report honestly.

Usage:
    python scripts/benchmark_tts.py --provider fake
    python scripts/benchmark_tts.py --provider piper
    python scripts/benchmark_tts.py --discover

``fake`` exercises the plumbing with the sine-tone TEST DOUBLE ONLY (not a
voice). ``piper`` attempts real Piper voices configured in
``config/tts.yaml``; for any language whose configured voice is null, it
discovers voices in the ``rhasspy/piper-voices`` Hugging Face repo,
downloads the smallest candidate for that language into the voice dir, and
benchmarks with it. Languages with no candidates (or a failed discovery/
download) are recorded as honest blocked rows. ``--discover`` only lists
the candidates found per language (name/size/path) and exits 0. Either
benchmark mode prints a Markdown table, writes ``results.json`` into the
workdir, and always exits 0 — a benchmark reports, it does not crash, and
it never invents a successful voice.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import httpx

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
from youtube_factory.providers.tts.benchmark import (
    PIPER_VOICES_TREE_URL,
    VoiceCandidate,
    download_voice,
    ensure_configured_voice_downloaded,
    parse_voice_listing,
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


def _fetch_tree_json(client: httpx.Client) -> list[dict]:
    """Fetch the piper-voices HF tree listing once (shared by all languages)."""
    response = client.get(PIPER_VOICES_TREE_URL, timeout=30)
    response.raise_for_status()
    tree_json = response.json()
    return tree_json if isinstance(tree_json, list) else []


def _discover_candidates_by_language(
    client: httpx.Client,
) -> dict[str, list[VoiceCandidate]]:
    tree_json = _fetch_tree_json(client)
    return {
        language: parse_voice_listing(tree_json, language)
        for language in ("en", "hi", "gu")
    }


def _run_discover(client: httpx.Client | None = None) -> int:
    """Print discovered Piper voice candidates per language; always exit 0."""
    owns_client = client is None
    http_client = client if client is not None else httpx.Client()
    try:
        candidates_by_language = _discover_candidates_by_language(http_client)
    except Exception as exc:  # noqa: BLE001 - report blocked, never crash
        print(f"blocked: voice discovery failed: {exc}", file=sys.stderr)
        return 0
    finally:
        if owns_client:
            http_client.close()

    for language in ("en", "hi", "gu"):
        candidates = candidates_by_language[language]
        print(f"{language}: {len(candidates)} candidate(s)")
        for candidate in candidates:
            print(
                f"  {candidate.name}  {candidate.size_bytes} bytes  {candidate.path}"
            )
    return 0


def _run_piper(
    workdir: Path,
    voice_dir: Path | None,
    client: httpx.Client | None = None,
) -> list[BenchmarkResult]:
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

    # 1) Every *configured* voice (en in the repo config) must have its
    #    .onnx model downloaded on this runner — the config names a voice
    #    but no model file exists locally/CI. No-op if already present.
    # 2) For every language with a null configured voice, discover real
    #    Piper candidates upstream and download the smallest one (fastest
    #    on a CPU runner). No candidates or a failed download stays an
    #    honest blocked row below — never a guessed/invented voice.
    configured_errors: dict[str, str] = {}
    discovered: dict[str, VoiceCandidate] = {}
    discovery_errors: dict[str, str] = {}
    languages_needing_voice = list(
        dict.fromkeys(
            language
            for language, gender in SAMPLE_PLAN
            if not voice_map.voice_for(language, gender)
        )
    )
    if languages_needing_voice or any(
        voice_map.voice_for(language, gender) for language, gender in SAMPLE_PLAN
    ):
        resolved_voice_dir.mkdir(parents=True, exist_ok=True)
        owns_client = client is None
        http_client = client if client is not None else httpx.Client()
        try:
            candidates_by_language = _discover_candidates_by_language(http_client)
            for language, gender in SAMPLE_PLAN:
                voice = voice_map.voice_for(language, gender)
                if voice and language not in configured_errors:
                    try:
                        ensure_configured_voice_downloaded(
                            voice, language, resolved_voice_dir, http_client
                        )
                        print(
                            f"ensured piper voice for {language}: {voice} "
                            f"-> {resolved_voice_dir / f'{voice}.onnx'}"
                        )
                    except Exception as exc:  # noqa: BLE001 - blocked rows
                        configured_errors[language] = (
                            f"blocked: configured voice download failed: {exc}"
                        )
            for language in languages_needing_voice:
                candidates = candidates_by_language.get(language, [])
                if not candidates:
                    continue
                candidate = candidates[0]
                model_path = download_voice(candidate, resolved_voice_dir, http_client)
                print(
                    f"downloaded piper voice for {language}: {candidate.name} "
                    f"({candidate.size_bytes} bytes) -> {model_path}"
                )
                discovered[language] = candidate
        except Exception as exc:  # noqa: BLE001 - blocked rows, never crash
            for language in languages_needing_voice:
                discovery_errors.setdefault(
                    language, f"blocked: voice discovery/download failed: {exc}"
                )
        finally:
            if owns_client:
                http_client.close()

    provider = PiperTTSProvider(resolved_voice_dir)

    results: list[BenchmarkResult] = []
    for language, gender in SAMPLE_PLAN:
        voice = voice_map.voice_for(language, gender)
        if not voice:
            candidate = discovered.get(language)
            if candidate is not None:
                voice = candidate.name
            elif language in discovery_errors:
                results.append(
                    _blocked_result(
                        "piper", language, gender, None, discovery_errors[language]
                    )
                )
                continue
            else:
                results.append(
                    _blocked_result(
                        "piper",
                        language,
                        gender,
                        None,
                        (
                            f"blocked: no piper voice candidates found for "
                            f"language {language!r} in rhasspy/piper-voices"
                        ),
                    )
                )
                continue
        elif language in configured_errors:
            results.append(
                _blocked_result("piper", language, gender, voice, configured_errors[language])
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
    parser.add_argument(
        "--discover",
        action="store_true",
        help=(
            "List Piper voice candidates per language (en/hi/gu) from "
            "rhasspy/piper-voices on Hugging Face and exit 0"
        ),
    )
    args = parser.parse_args(argv)

    if args.discover:
        return _run_discover()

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
