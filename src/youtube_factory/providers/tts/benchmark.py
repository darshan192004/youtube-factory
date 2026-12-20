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

import httpx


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


# --- Piper voice discovery (rhasspy/piper-voices on Hugging Face) ----------
# Discovery only lists what the upstream repo actually contains; a language
# with no candidate simply yields no rows to try, never an invented voice.

PIPER_VOICES_REPO = "rhasspy/piper-voices"
PIPER_VOICES_TREE_URL = (
    f"https://huggingface.co/api/models/{PIPER_VOICES_REPO}/tree/main?recursive=true"
)
PIPER_VOICES_RESOLVE_BASE = f"https://huggingface.co/{PIPER_VOICES_REPO}/resolve/main"
SUPPORTED_VOICE_LANGUAGES = frozenset({"en", "hi", "gu"})
MAX_VOICE_MODEL_BYTES = 200 * 1024 * 1024
# HF's tree endpoint caps pages at 1000 entries and paginates via Link
# headers; the full piper-voices tree exceeds one page.
MAX_TREE_PAGES = 10


@dataclass(frozen=True)
class VoiceCandidate:
    """One downloadable Piper ``.onnx`` model found in the HF tree listing."""

    name: str
    path: str
    size_bytes: int


def parse_voice_listing(tree_json: list[dict], language: str) -> list[VoiceCandidate]:
    """Filter a raw HF tree listing to Piper voices for ``language``.

    Keeps only ``type == "file"`` entries whose path is under
    ``"<language>/"`` and ends with ``.onnx`` (which excludes the sibling
    ``.onnx.json`` config files), skips models over 200 MB, dedupes by
    voice name (file-name stem, keeping the smallest), and sorts by size
    ascending so callers prefer the smallest/fastest model on CPU runners.
    Unsupported languages yield no candidates.
    """
    if language not in SUPPORTED_VOICE_LANGUAGES:
        return []
    prefix = f"{language}/"
    best_by_name: dict[str, VoiceCandidate] = {}
    for entry in tree_json or []:
        if not isinstance(entry, dict) or entry.get("type") != "file":
            continue
        path = entry.get("path")
        if (
            not isinstance(path, str)
            or not path.startswith(prefix)
            or not path.endswith(".onnx")
        ):
            continue
        size_raw = entry.get("size")
        if isinstance(size_raw, bool) or not isinstance(size_raw, (int, float)):
            continue
        size_bytes = int(size_raw)
        if size_bytes < 0 or size_bytes > MAX_VOICE_MODEL_BYTES:
            continue
        name = Path(path).name[: -len(".onnx")]
        if not name:
            continue
        candidate = VoiceCandidate(name=name, path=path, size_bytes=size_bytes)
        existing = best_by_name.get(name)
        if existing is None or size_bytes < existing.size_bytes:
            best_by_name[name] = candidate
    return sorted(best_by_name.values(), key=lambda c: (c.size_bytes, c.name))


def discover_voices(language: str, client: httpx.Client) -> list[VoiceCandidate]:
    """List Piper voice candidates for ``language`` from Hugging Face.

    Follows ``Link: rel="next"`` pagination — the tree endpoint returns at
    most 1000 entries per page, and voices beyond the first page (such as
    the configured ``en_US-lessac-medium``) would otherwise be missing.
    """
    if language not in SUPPORTED_VOICE_LANGUAGES:
        return []
    url: str | None = PIPER_VOICES_TREE_URL
    collected: list[dict] = []
    for _ in range(MAX_TREE_PAGES):
        if url is None:
            break
        response = client.get(url, timeout=30)
        response.raise_for_status()
        tree_json = response.json()
        if not isinstance(tree_json, list):
            break
        collected.extend(tree_json)
        next_link = response.links.get("next")
        url = next_link.get("url") if next_link else None
    return parse_voice_listing(collected, language)


def _stream_download(client: httpx.Client, url: str, dest: Path) -> None:
    # HF resolve URLs 302-redirect to the file CDN; follow them.
    with client.stream("GET", url, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        with dest.open("wb") as handle:
            for chunk in response.iter_bytes():
                if chunk:
                    handle.write(chunk)


def download_voice(
    candidate: VoiceCandidate, dest_dir: Path, client: httpx.Client
) -> Path:
    """Download ``candidate`` model + ``.onnx.json`` config into ``dest_dir``.

    Files land flat in ``dest_dir`` under their file names (e.g.
    ``en_US-lessac-high.onnx``), matching ``PiperTTSProvider`` voice
    resolution. Returns the model path.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = Path(candidate.path).name
    model_path = dest_dir / filename
    config_path = dest_dir / f"{filename}.json"
    base_url = f"{PIPER_VOICES_RESOLVE_BASE}/{candidate.path}"
    _stream_download(client, base_url, model_path)
    _stream_download(client, f"{base_url}.json", config_path)
    return model_path


def ensure_configured_voice_downloaded(
    voice_name: str, language: str, dest_dir: Path, client: httpx.Client
) -> Path:
    """Download a *configured* Piper voice if its model is not already present.

    The benchmark/production runners have no cached model files, so a voice
    that is configured in ``config/tts.yaml`` still needs its ``.onnx``
    fetched before synthesis. No-op when the model file already exists in
    ``dest_dir``; raises when the voice name is not in the upstream tree.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    expected_model = dest_dir / f"{voice_name}.onnx"
    if expected_model.exists():
        return expected_model
    candidates = discover_voices(language, client)
    match = next((c for c in candidates if c.name == voice_name), None)
    if match is None:
        raise RuntimeError(
            f"configured voice {voice_name!r} not found in rhasspy/piper-voices for {language!r}"
        )
    return download_voice(match, dest_dir, client)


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
