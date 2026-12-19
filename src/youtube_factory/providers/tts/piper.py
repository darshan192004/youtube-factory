"""Piper ONNX TTS provider — honest blocked behaviour, no fake success.

``piper_onnx`` is imported lazily, only inside :meth:`synthesize`, so
importing this module never requires the optional dependency. If the
library, the voice model file, or its config is unavailable, synthesis
raises :class:`ProviderUnavailable` with a ``blocked: ...`` message
instead of pretending to speak.

Voice resolution: ``voice`` (with ``language``) maps to
``<lang>_<voice>.onnx`` plus ``<lang>_<voice>.onnx.json`` inside the
voice model directory. A bare ``<voice>.onnx`` already carrying the
language prefix is also accepted. No voice is downloaded or guessed.
"""

from __future__ import annotations

import json
import struct
import wave
from pathlib import Path

from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.providers.tts.base import AudioInfo


class PiperTTSProvider:
    """Piper via the optional ``piper-onnx`` package (``piper_onnx`` module)."""

    name = "piper"

    def __init__(self, voice_model_dir: Path, name: str = "piper") -> None:
        self.voice_model_dir = Path(voice_model_dir)
        self.name = name

    # --- voice file resolution -------------------------------------------
    def _resolve_voice_files(
        self, language: str, voice: str | None
    ) -> tuple[Path, Path]:
        if not voice:
            raise ProviderUnavailable(
                "blocked: no voice specified for piper synthesis "
                f"(language={language!r}); configure a benchmarked voice first"
            )
        clean = voice.strip()
        for suffix in (".onnx.json", ".onnx"):
            if clean.lower().endswith(suffix):
                clean = clean[: -len(suffix)]
                break

        stems: list[str] = []
        for stem in (f"{language}_{clean}", clean):
            if stem not in stems:
                stems.append(stem)

        for stem in stems:
            model = self.voice_model_dir / f"{stem}.onnx"
            if model.exists():
                config = self.voice_model_dir / f"{stem}.onnx.json"
                if not config.exists():
                    alt = self.voice_model_dir / f"{stem}.json"
                    if alt.exists():
                        config = alt
                return model, config

        expected = self.voice_model_dir / f"{language}_{clean}.onnx"
        raise ProviderUnavailable(
            f"blocked: piper voice file not found: {expected} "
            f"(and {expected.with_suffix('.onnx.json')}); "
            "no voice has been downloaded or benchmarked for this language/gender"
        )

    # --- synthesis ---------------------------------------------------------
    def synthesize(
        self,
        text: str,
        language: str,
        gender: str,
        out_wav: Path,
        voice: str | None = None,
    ) -> AudioInfo:
        # Local imports: lazy optional dependency + avoids audio package cycle.
        from youtube_factory.audio.validate import validate_wav

        out_wav = Path(out_wav)
        model_path, config_path = self._resolve_voice_files(language, voice)

        try:
            import piper_onnx
        except Exception as exc:  # ImportError or broken shared library, etc.
            raise ProviderUnavailable(
                f"blocked: piper_onnx is not available ({exc}); "
                "install piper-onnx to benchmark real piper voices"
            ) from exc

        try:
            self._synthesize_with_module(
                piper_onnx, text, model_path, config_path, out_wav
            )
        except ProviderUnavailable:
            raise
        except Exception as exc:
            raise ProviderUnavailable(
                f"blocked: piper synthesis failed for voice {voice!r} "
                f"({model_path}): {exc}"
            ) from exc

        return validate_wav(out_wav)

    def _synthesize_with_module(
        self,
        piper_onnx: object,
        text: str,
        model_path: Path,
        config_path: Path,
        out_wav: Path,
    ) -> None:
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        piper_cls = getattr(piper_onnx, "Piper", None)
        if piper_cls is not None:
            # piper-onnx (thewh1teagle/piper-onnx): Piper(model, config).create(text)
            # -> (samples, sample_rate); samples are float PCM in [-1, 1]
            # (or int16-like values depending on version).
            engine = piper_cls(str(model_path), str(config_path))
            result = self._call_create(engine, text)
            samples, sample_rate = self._unpack_create_result(result, config_path)
            self._write_pcm16_wav(out_wav, samples, sample_rate)
            return

        piper_voice_cls = getattr(piper_onnx, "PiperVoice", None)
        if piper_voice_cls is not None:
            # rhasspy/piper-style API if a build exposes it under piper_onnx.
            load = getattr(piper_voice_cls, "load", None)
            if load is None:
                raise ProviderUnavailable(
                    "blocked: piper_onnx.PiperVoice has no load() API; "
                    "cannot synthesize honestly"
                )
            try:
                engine_voice = load(str(model_path), config_path=str(config_path))
            except TypeError:
                engine_voice = load(model_path, config_path)
            with wave.open(str(out_wav), "wb") as wf:
                engine_voice.synthesize(text, wf)
            return

        raise ProviderUnavailable(
            "blocked: piper_onnx exposes neither Piper nor PiperVoice; "
            "cannot synthesize honestly with this build"
        )

    @staticmethod
    def _call_create(engine: object, text: str) -> object:
        create = engine.create  # type: ignore[attr-defined]
        try:
            return create(text, is_phonemes=False)
        except TypeError:
            return create(text)

    def _unpack_create_result(
        self, result: object, config_path: Path
    ) -> tuple[object, int]:
        if isinstance(result, tuple) and len(result) == 2:
            samples, sample_rate = result
            return samples, int(sample_rate)  # type: ignore[arg-type]
        return result, self._sample_rate_from_config(config_path)

    @staticmethod
    def _sample_rate_from_config(config_path: Path) -> int:
        try:
            data = json.loads(Path(config_path).read_text(encoding="utf-8"))
            rate = data.get("audio", {}).get("sample_rate")  # type: ignore[attr-defined]
            if isinstance(rate, (int, float)) and rate > 0:
                return int(rate)
        except (OSError, ValueError, AttributeError, TypeError):
            return 22050
        return 22050

    @staticmethod
    def _write_pcm16_wav(out_wav: Path, samples: object, sample_rate: int) -> None:
        values = PiperTTSProvider._samples_to_int16(samples)
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(struct.pack("<" + "h" * len(values), *values))

    @staticmethod
    def _samples_to_int16(samples: object) -> list[int]:
        raw: object = samples
        dtype = str(getattr(raw, "dtype", ""))
        tolist = getattr(raw, "tolist", None)
        if callable(tolist):
            raw = tolist()

        values = list(raw)  # type: ignore[arg-type]
        if "float" in dtype or any(isinstance(v, float) for v in values):
            converted: list[int] = []
            for value in values:
                clamped = max(-1.0, min(1.0, float(value)))
                converted.append(round(clamped * 32767))
            return converted
        return [max(-32768, min(32767, int(v))) for v in values]
