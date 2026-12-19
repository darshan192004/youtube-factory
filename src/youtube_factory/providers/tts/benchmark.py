"""TTS benchmarking harness (offline, honest rows only).

Each sample is timed and validated independently. Failures are recorded
as ``success=False`` rows with the underlying error string preserved —
benchmarking must never crash on a blocked provider, and a sine-tone
test double row must never be mistaken for a measured voice.
"""

from __future__ import annotations

import time
import tracemalloc
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class BenchmarkResult:
    provider: str
    model: str
    voice: str | None
    language: str
    gender: str
    success: bool
    generation_seconds: float
    peak_memory_mb: float | None
    duration_seconds: float
    audio_valid: bool
    errors: list[str] = field(default_factory=list)


def _provider_name(provider: object) -> str:
    name = getattr(provider, "name", None)
    return str(name) if name else "unknown"


def _provider_model(provider: object, fallback: str) -> str:
    model = getattr(provider, "model", None)
    return str(model) if model else fallback


def _peak_mb() -> float | None:
    try:
        _, peak = tracemalloc.get_traced_memory()
    except (RuntimeError, ValueError):
        return None
    return peak / (1024 * 1024)


def run_benchmark(
    provider: object,
    samples: list[tuple[str, str, str, str | None]],
    workdir: Path,
) -> list[BenchmarkResult]:
    """Run ``samples`` = [(language, gender, text, voice), ...] through provider.

    Measures wall time and ``tracemalloc`` peak per sample, validates the
    written WAV independently, and catches every per-sample exception.
    ``success`` requires both a clean synthesis return (no exception, and
    no invalid ``AudioInfo`` reported by the provider) and a valid WAV.
    """
    from youtube_factory.audio.validate import validate_wav

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    provider_name = _provider_name(provider)
    model = _provider_model(provider, provider_name)
    results: list[BenchmarkResult] = []

    was_tracing = tracemalloc.is_tracing()
    for index, (language, gender, text, voice) in enumerate(samples):
        out_wav = workdir / f"sample_{index:02d}_{language}_{gender}.wav"
        errors: list[str] = []
        info = None
        duration = 0.0
        audio_valid = False

        if not was_tracing:
            tracemalloc.start()
        else:
            reset_peak = getattr(tracemalloc, "reset_peak", None)
            if callable(reset_peak):
                reset_peak()

        start = time.perf_counter()
        try:
            info = provider.synthesize(  # type: ignore[attr-defined]
                text, language, gender, out_wav, voice=voice
            )
        except Exception as exc:  # noqa: BLE001 - per-sample isolation is the contract
            errors.append(str(exc) or exc.__class__.__name__)
        finally:
            generation_seconds = time.perf_counter() - start
            peak_memory_mb = _peak_mb()
            if not was_tracing:
                tracemalloc.stop()

        if info is not None and not getattr(info, "valid", True):
            info_errors = getattr(info, "errors", None) or []
            errors.extend(str(e) for e in info_errors)
            if not info_errors:
                errors.append("provider reported invalid audio")

        checked = validate_wav(out_wav)
        duration = checked.duration_seconds
        audio_valid = checked.valid
        if not audio_valid:
            for error in checked.errors or ["audio validation failed"]:
                if error not in errors:
                    errors.append(error)

        success = not errors and audio_valid
        results.append(
            BenchmarkResult(
                provider=provider_name,
                model=model,
                voice=voice,
                language=language,
                gender=gender,
                success=success,
                generation_seconds=float(generation_seconds),
                peak_memory_mb=peak_memory_mb,
                duration_seconds=float(duration),
                audio_valid=audio_valid,
                errors=errors,
            )
        )

    return results


def _escape_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def results_to_markdown_table(results: list[BenchmarkResult]) -> str:
    """Render results as the docs/TTS_BENCHMARK.md results table."""
    lines = [
        (
            "| Provider | Model | Voice | Lang | Gender | Success | Gen. time (s) "
            "| Peak RAM | Out duration (s) | Audio validation | Notes/errors |"
        ),
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for result in results:
        peak = (
            f"{result.peak_memory_mb:.2f} MB"
            if result.peak_memory_mb is not None
            else "-"
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    _escape_cell(result.provider),
                    _escape_cell(result.model),
                    _escape_cell(result.voice if result.voice is not None else "-"),
                    _escape_cell(result.language),
                    _escape_cell(result.gender),
                    "yes" if result.success else "no",
                    f"{result.generation_seconds:.3f}",
                    peak,
                    f"{result.duration_seconds:.2f}",
                    "yes" if result.audio_valid else "no",
                    _escape_cell("; ".join(result.errors)),
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"
