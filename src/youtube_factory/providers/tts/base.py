"""TTS provider contract: ``AudioInfo``, ``TTSProvider``, ``VoiceMap``.

No provider is selected and no voice is claimed by this module; it only
defines the interface other lanes code against.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass
class AudioInfo:
    path: str
    duration_seconds: float
    sample_rate: int
    channels: int
    silent: bool
    clipped: bool
    valid: bool
    errors: list[str] = field(default_factory=list)


class TTSProvider(Protocol):
    name: str

    def synthesize(
        self,
        text: str,
        language: str,
        gender: str,
        out_wav: Path,
        voice: str | None = None,
    ) -> AudioInfo:
        """Synthesize ``text`` to ``out_wav`` and report what was written."""
        ...


class VoiceMap:
    """Dict-like ``{language: {gender: voice}}`` mapping from config.

    ``null``/missing voices are preserved as ``None`` — they mean
    "not configured / not benchmarked", never a guessed voice.
    """

    def __init__(
        self,
        voices: dict[str, dict[str, str | None]] | None = None,
    ) -> None:
        # Normalise one level so lookups never KeyError on odd shapes.
        self._voices: dict[str, dict[str, str | None]] = {}
        if voices:
            for language, by_gender in voices.items():
                if isinstance(by_gender, dict):
                    self._voices[str(language)] = {
                        str(gender): (str(voice) if voice is not None else None)
                        for gender, voice in by_gender.items()
                    }
                else:
                    self._voices[str(language)] = {}

    @classmethod
    def from_config_tts_yaml(cls, path: Path) -> VoiceMap:
        """Read ``config/tts.yaml``: ``{tts: {voices: {lang: {gender: voice}}}}``."""
        import yaml  # local: PyYAML is a project dependency, kept lazy here

        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        voices: dict[str, dict[str, str | None]] = {}
        if isinstance(data, dict):
            tts = data.get("tts") or {}
            if isinstance(tts, dict):
                raw = tts.get("voices") or {}
                if isinstance(raw, dict):
                    for language, by_gender in raw.items():
                        if isinstance(by_gender, dict):
                            voices[str(language)] = {
                                str(gender): (
                                    str(voice) if voice is not None else None
                                )
                                for gender, voice in by_gender.items()
                            }
        return cls(voices)

    def voice_for(self, language: str, gender: str) -> str | None:
        """Configured voice for (language, gender), or ``None`` if unset."""
        return self._voices.get(language, {}).get(gender)

    # --- dict-like surface -------------------------------------------------
    def __getitem__(self, language: str) -> dict[str, str | None]:
        return self._voices[language]

    def __contains__(self, language: object) -> bool:
        return language in self._voices

    def __iter__(self) -> Iterator[str]:
        return iter(self._voices)

    def __len__(self) -> int:
        return len(self._voices)

    def get(self, language: str, default: object = None) -> object:
        return self._voices.get(language, default)

    def keys(self):
        return self._voices.keys()

    def items(self):
        return self._voices.items()

    def values(self):
        return self._voices.values()

    def to_dict(self) -> dict[str, dict[str, str | None]]:
        return {lang: dict(by_gender) for lang, by_gender in self._voices.items()}
