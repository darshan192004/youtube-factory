"""TTS providers: contract, fake test double, Piper, benchmark, scene audio.

No voice is claimed by this package; see docs/TTS_BENCHMARK.md — voices
exist only once a benchmarked result is measured on a runner.
"""

from youtube_factory.providers.tts.base import AudioInfo, TTSProvider, VoiceMap
from youtube_factory.providers.tts.benchmark import (
    BenchmarkResult,
    results_to_markdown_table,
    run_benchmark,
)
from youtube_factory.providers.tts.fake import FakeToneTTSProvider
from youtube_factory.providers.tts.piper import PiperTTSProvider
from youtube_factory.providers.tts.scene_audio import synthesize_scenes

__all__ = [
    "AudioInfo",
    "BenchmarkResult",
    "FakeToneTTSProvider",
    "PiperTTSProvider",
    "TTSProvider",
    "VoiceMap",
    "results_to_markdown_table",
    "run_benchmark",
    "synthesize_scenes",
]
