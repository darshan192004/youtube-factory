"""TTS providers, WAV validation/concat, benchmark, and scene audio.

FakeTone is a test double that writes sine waves; these tests prove the
pipeline plumbing only and claim no real voice.
"""

from __future__ import annotations

import struct
import wave
from pathlib import Path

import pytest

from youtube_factory.audio import concat_wavs, validate_wav
from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.providers.tts import (
    FakeToneTTSProvider,
    PiperTTSProvider,
    VoiceMap,
    results_to_markdown_table,
    run_benchmark,
    synthesize_scenes,
)
from youtube_factory.scripting.scripts import Scene

EN_SENTENCE = "The river wound through the valley toward the distant sea."
HI_SENTENCE = "नदी घाटी से होकर दूर समुद्र की ओर बहती थी।"
GU_SENTENCE = "નદી ખીણમાંથી પસાર થઈને દૂર સમુદ્ર તરફ વહેતી હતી."


def _write_wav(
    path: Path,
    samples: list[int],
    *,
    sample_rate: int = 22050,
    channels: int = 1,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))
    return path


def _tone_samples(count: int = 2205) -> list[int]:
    return [10000 if i % 2 == 0 else -10000 for i in range(count)]


# --- validate_wav -----------------------------------------------------------


def test_validate_fake_tone_is_valid_and_not_silent(tmp_path):
    out = tmp_path / "tone.wav"
    info = FakeToneTTSProvider().synthesize(EN_SENTENCE, "en", "male", out)
    assert info.valid
    assert not info.silent
    assert not info.clipped
    assert info.duration_seconds > 0
    assert info.sample_rate == 22050
    assert info.channels == 1

    checked = validate_wav(out)
    assert checked.valid
    assert not checked.silent
    assert checked.errors == []


def test_validate_silent_wav_flagged_invalid(tmp_path):
    path = _write_wav(tmp_path / "silent.wav", [0] * 2205)
    info = validate_wav(path)
    assert info.silent
    assert not info.valid
    assert info.errors


def test_validate_corrupt_file_invalid_without_raising(tmp_path):
    path = tmp_path / "corrupt.wav"
    path.write_bytes(b"this is not a wav file at all")
    info = validate_wav(path)
    assert not info.valid
    assert info.errors
    assert info.duration_seconds == 0


def test_validate_missing_file_invalid_without_raising(tmp_path):
    info = validate_wav(tmp_path / "nope.wav")
    assert not info.valid
    assert info.errors


def test_validate_stereo_tone_is_valid(tmp_path):
    samples: list[int] = []
    for _ in range(2205):
        samples.extend([8000, -8000])
    path = _write_wav(tmp_path / "stereo.wav", samples, channels=2)
    info = validate_wav(path)
    assert info.channels == 2
    assert info.valid
    assert not info.silent


def test_validate_stereo_silence_flagged(tmp_path):
    path = _write_wav(tmp_path / "stereo_silent.wav", [0] * 4410, channels=2)
    info = validate_wav(path)
    assert info.channels == 2
    assert info.silent
    assert not info.valid


def test_validate_clipped_wav_flagged(tmp_path):
    samples = [32767, -32768] * 1100 + [10000, -10000] * 10
    path = _write_wav(tmp_path / "clipped.wav", samples)
    info = validate_wav(path)
    assert info.clipped
    assert not info.valid


def test_validate_unsupported_channel_count_invalid(tmp_path):
    # wave module itself allows >2 channels; validation must reject them.
    path = _write_wav(tmp_path / "tri.wav", _tone_samples(3000), channels=3)
    info = validate_wav(path)
    assert info.channels == 3
    assert not info.valid


# --- concat_wavs ------------------------------------------------------------


def test_concat_wavs_duration_is_sum(tmp_path):
    a = _write_wav(tmp_path / "a.wav", _tone_samples(11025))
    b = _write_wav(tmp_path / "b.wav", _tone_samples(5513))
    out = tmp_path / "joined.wav"
    info = concat_wavs([a, b], out)
    assert info.valid
    assert info.duration_seconds == pytest.approx(
        0.5 + 5513 / 22050, abs=0.01
    )


def test_concat_wavs_stereo_uses_same_params(tmp_path):
    samples: list[int] = []
    for _ in range(2205):
        samples.extend([7000, -7000])
    a = _write_wav(tmp_path / "a.wav", samples, channels=2)
    b = _write_wav(tmp_path / "b.wav", samples, channels=2)
    info = concat_wavs([a, b], tmp_path / "joined.wav")
    assert info.channels == 2
    assert info.valid
    assert info.duration_seconds == pytest.approx(0.2, abs=0.01)


def test_concat_wavs_param_mismatch_raises(tmp_path):
    a = _write_wav(tmp_path / "a.wav", _tone_samples(2205), sample_rate=22050)
    b = _write_wav(tmp_path / "b.wav", _tone_samples(2205), sample_rate=44100)
    with pytest.raises(ValueError, match="mismatch"):
        concat_wavs([a, b], tmp_path / "joined.wav")


def test_concat_wavs_channel_mismatch_raises(tmp_path):
    a = _write_wav(tmp_path / "mono.wav", _tone_samples(2205), channels=1)
    b = _write_wav(tmp_path / "stereo.wav", _tone_samples(4410), channels=2)
    with pytest.raises(ValueError, match="mismatch"):
        concat_wavs([a, b], tmp_path / "joined.wav")


def test_concat_wavs_empty_input_raises(tmp_path):
    with pytest.raises(ValueError):
        concat_wavs([], tmp_path / "joined.wav")


# --- FakeToneTTSProvider ----------------------------------------------------


@pytest.mark.parametrize(
    ("language", "text"),
    [("en", EN_SENTENCE), ("hi", HI_SENTENCE), ("gu", GU_SENTENCE)],
)
def test_fake_tone_creates_playable_wav_per_language(tmp_path, language, text):
    out = tmp_path / f"{language}.wav"
    info = FakeToneTTSProvider().synthesize(text, language, "female", out)
    assert out.exists()
    assert info.valid
    assert validate_wav(out).valid


def test_fake_tone_duration_grows_with_words(tmp_path):
    provider = FakeToneTTSProvider()
    short = provider.synthesize("Short.", "en", "male", tmp_path / "short.wav")
    long = provider.synthesize(
        EN_SENTENCE + " " + EN_SENTENCE, "en", "male", tmp_path / "long.wav"
    )
    assert long.duration_seconds > short.duration_seconds


def test_fake_tone_is_deterministic(tmp_path):
    provider = FakeToneTTSProvider()
    provider.synthesize(EN_SENTENCE, "en", "male", tmp_path / "one.wav")
    provider.synthesize(EN_SENTENCE, "en", "male", tmp_path / "two.wav")
    assert (tmp_path / "one.wav").read_bytes() == (tmp_path / "two.wav").read_bytes()


# --- VoiceMap ---------------------------------------------------------------


def test_voice_map_null_and_missing_handling():
    voices = VoiceMap({"en": {"male": "ryan", "female": None}, "hi": {"male": None}})
    assert voices.voice_for("en", "male") == "ryan"
    assert voices.voice_for("en", "female") is None
    assert voices.voice_for("hi", "male") is None
    assert voices.voice_for("hi", "female") is None
    assert voices.voice_for("gu", "male") is None


def test_voice_map_from_repo_config_en_configured_indic_blocked():
    """English voice is benchmarked+configured; hi/gu stay blocked until a viable free voice exists."""
    repo_root = Path(__file__).resolve().parent.parent
    voices = VoiceMap.from_config_tts_yaml(repo_root / "config" / "tts.yaml")
    assert voices.voice_for("en", "male") == "en_US-lessac-medium"
    assert voices.voice_for("en", "female") == "en_US-lessac-medium"
    for language in ("hi", "gu"):
        for gender in ("male", "female"):
            assert voices.voice_for(language, gender) is None


def test_voice_map_from_config_yaml_values(tmp_path):
    config = tmp_path / "tts.yaml"
    config.write_text(
        "tts:\n"
        "  voices:\n"
        "    en:\n"
        "      male: ryan\n"
        "      female: null\n"
        "    hi:\n"
        "      male: arjun\n"
        "      female: priya\n",
        encoding="utf-8",
    )
    voices = VoiceMap.from_config_tts_yaml(config)
    assert voices.voice_for("en", "male") == "ryan"
    assert voices.voice_for("en", "female") is None
    assert voices.voice_for("hi", "female") == "priya"
    assert voices["en"]["male"] == "ryan"


# --- PiperTTSProvider (blocked paths only) ----------------------------------


def test_piper_missing_voice_file_raises_provider_unavailable(tmp_path):
    provider = PiperTTSProvider(tmp_path)
    with pytest.raises(ProviderUnavailable, match="blocked"):
        provider.synthesize(EN_SENTENCE, "en", "male", tmp_path / "out.wav", voice="ryan")


def test_piper_no_voice_raises_provider_unavailable(tmp_path):
    provider = PiperTTSProvider(tmp_path)
    with pytest.raises(ProviderUnavailable, match="blocked"):
        provider.synthesize(EN_SENTENCE, "en", "male", tmp_path / "out.wav", voice=None)


def test_piper_dummy_model_without_library_is_blocked(tmp_path):
    (tmp_path / "en_ryan.onnx").write_bytes(b"not a real model")
    provider = PiperTTSProvider(tmp_path)
    with pytest.raises(ProviderUnavailable, match="blocked"):
        provider.synthesize(EN_SENTENCE, "en", "male", tmp_path / "out.wav", voice="ryan")


def test_piper_with_mocked_library_writes_valid_wav(tmp_path, monkeypatch):
    import sys
    import types

    voices = tmp_path / "voices"
    voices.mkdir()
    (voices / "en_ryan.onnx").write_bytes(b"fake model")
    (voices / "en_ryan.onnx.json").write_text('{"audio": {"sample_rate": 22050}}')

    seen = {}

    class _FakePiper:
        def __init__(self, model_path, config_path):
            seen["model"] = model_path
            seen["config"] = config_path

        def create(self, text, is_phonemes=False):
            seen["text"] = text
            seen["is_phonemes"] = is_phonemes
            return ([0.0, 0.5, -0.5, 0.25] * 3000, 22050)

    fake_module = types.ModuleType("piper_onnx")
    fake_module.Piper = _FakePiper
    monkeypatch.setitem(sys.modules, "piper_onnx", fake_module)

    out = tmp_path / "spoken.wav"
    info = PiperTTSProvider(voices).synthesize(
        EN_SENTENCE, "en", "male", out, voice="ryan"
    )
    assert info.valid
    assert validate_wav(out).valid
    assert seen["model"].endswith("en_ryan.onnx")
    assert seen["text"] == EN_SENTENCE


# --- benchmark --------------------------------------------------------------


class _AlwaysFailsProvider:
    name = "always-fails"

    def synthesize(self, text, language, gender, out_wav, voice=None):
        raise ProviderUnavailable("blocked: no voice configured/benchmarked")


def test_run_benchmark_records_failure_rows_without_raising(tmp_path):
    results = run_benchmark(
        _AlwaysFailsProvider(),
        [("en", "male", EN_SENTENCE, "ryan"), ("hi", "female", HI_SENTENCE, None)],
        tmp_path / "bench",
    )
    assert len(results) == 2
    assert all(not result.success for result in results)
    assert all(not result.audio_valid for result in results)
    assert all(result.errors for result in results)
    assert results[0].language == "en"
    assert results[0].voice == "ryan"
    assert results[1].language == "hi"
    assert all(result.generation_seconds >= 0 for result in results)
    assert all(
        result.peak_memory_mb is None or result.peak_memory_mb >= 0 for result in results
    )


def test_run_benchmark_fake_tone_success_rows_and_markdown(tmp_path):
    results = run_benchmark(
        FakeToneTTSProvider(),
        [
            ("en", "male", EN_SENTENCE, None),
            ("hi", "female", HI_SENTENCE, None),
            ("gu", "male", GU_SENTENCE, None),
        ],
        tmp_path / "bench",
    )
    assert all(result.success for result in results)
    assert all(result.audio_valid for result in results)
    assert all(result.duration_seconds > 0 for result in results)

    table = results_to_markdown_table(results)
    assert "| Provider |" in table
    assert "fake-tone" in table
    assert "en" in table
    assert "hi" in table
    assert "gu" in table


def test_results_to_markdown_table_empty_results():
    table = results_to_markdown_table([])
    assert "| Provider |" in table


# --- synthesize_scenes ------------------------------------------------------


class _FlakyOnceProvider:
    """Fails (raises) on the very first call only, then delegates to fake tone."""

    name = "flaky-once"

    def __init__(self) -> None:
        self.calls = 0
        self._fake = FakeToneTTSProvider()

    def synthesize(self, text, language, gender, out_wav, voice=None):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("transient failure")
        return self._fake.synthesize(text, language, gender, out_wav, voice=voice)


class _SilentOnceProvider:
    """Writes a silent WAV on the first call only, then delegates to fake tone."""

    name = "silent-once"

    def __init__(self) -> None:
        self.calls = 0
        self._fake = FakeToneTTSProvider()

    def synthesize(self, text, language, gender, out_wav, voice=None):
        self.calls += 1
        if self.calls == 1:
            return validate_wav(_write_wav(Path(out_wav), [0] * 2205))
        return self._fake.synthesize(text, language, gender, out_wav, voice=voice)


def test_synthesize_scenes_retries_failed_chunk_once(tmp_path):
    provider = _FlakyOnceProvider()
    scenes = [
        Scene(id="s1", narration=EN_SENTENCE),
        Scene(id="s2", narration="Streams changed the valley forever."),
    ]
    paths = synthesize_scenes(
        provider,
        scenes,
        "en",
        "male",
        VoiceMap({"en": {"male": "ryan"}}),
        tmp_path / "scenes",
    )
    assert [p.name for p in paths] == ["s1.wav", "s2.wav"]
    assert all(p.exists() and validate_wav(p).valid for p in paths)
    # s1: fail + retry (2 calls); s2: 1 call.
    assert provider.calls == 3


def test_synthesize_scenes_retries_silent_audio_once(tmp_path):
    provider = _SilentOnceProvider()
    scenes = [Scene(id="s1", narration=EN_SENTENCE)]
    paths = synthesize_scenes(
        provider, scenes, "en", "female", VoiceMap({}), tmp_path / "scenes"
    )
    assert provider.calls == 2
    assert validate_wav(paths[0]).valid


def test_synthesize_scenes_failure_raises_listing_scene_id(tmp_path):
    class _AlwaysFails:
        name = "always-fails"

        def __init__(self) -> None:
            self.calls = 0

        def synthesize(self, text, language, gender, out_wav, voice=None):
            self.calls += 1
            raise RuntimeError("provider down")

    provider = _AlwaysFails()
    scenes = [Scene(id="bad-scene", narration=EN_SENTENCE)]
    with pytest.raises(ProviderUnavailable, match="bad-scene"):
        synthesize_scenes(
            provider, scenes, "en", "male", VoiceMap({}), tmp_path / "scenes"
        )
    # Exactly one retry for the failed chunk.
    assert provider.calls == 2


def test_synthesize_scenes_partial_failure_still_reports_bad_id(tmp_path):
    class _FailsOnBadText:
        name = "fails-on-bad"

        def __init__(self) -> None:
            self._fake = FakeToneTTSProvider()

        def synthesize(self, text, language, gender, out_wav, voice=None):
            if "bad" in text:
                raise RuntimeError("cannot say this")
            return self._fake.synthesize(text, language, gender, out_wav, voice=voice)

    scenes = [
        Scene(id="s-ok", narration=EN_SENTENCE),
        Scene(id="s-bad", narration="This is bad text."),
    ]
    with pytest.raises(ProviderUnavailable, match="s-bad"):
        synthesize_scenes(
            _FailsOnBadText(), scenes, "en", "male", VoiceMap({}), tmp_path / "scenes"
        )
    assert validate_wav(tmp_path / "scenes" / "s-ok.wav").valid
