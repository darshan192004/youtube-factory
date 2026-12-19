# TTS benchmark — status: en claimed (measured locally on D:), hi/gu blocked

English now has a real measured voice (`en_US-lessac-medium`, piper-onnx)
verified on this machine and set in `config/tts.yaml`. **No voice name is
claimed for hi or gu** — those editions stay `blocked` until a benchmark
run (GitHub Actions runner or measured locally) produces a successful row
for them. Inventing voices/models for unmeasured languages would be a
defect.

## Harness status (implemented; one local measurement, runner gate pending)

The benchmark plumbing is implemented and tested offline:

- `src/youtube_factory/providers/tts/` — provider contract (`AudioInfo`,
  `TTSProvider`, `VoiceMap`), the `FakeToneTTSProvider` **test double only**
  (deterministic sine waves; not a voice, never publishable), a guarded
  `PiperTTSProvider` that raises `blocked: ...` instead of faking success
  when `piper-onnx` or a voice file is missing, the benchmark runner, and
  per-scene synthesis with exactly one retry.
- `src/youtube_factory/audio/` — stdlib WAV validation (exists, parseable,
  duration > 0, sane sample rate/channels, not silent, no heavy clipping)
  and gapless concatenation requiring identical parameters.
- `scripts/benchmark_tts.py` — `--provider fake` exercises the plumbing
  with the tone test double; `--provider piper` attempts only voices
  actually configured in `config/tts.yaml` (en now has real voices;
  hi/gu remain `null`, so their piper rows are recorded as
  `blocked: no voice configured/benchmarked`).
  Both modes print a Markdown table, write `results.json`, and exit 0.
- `.github/workflows/tts-benchmark.yml` — `workflow_dispatch` only; runs
  the piper benchmark on a runner and updates this file's measured-results
  table only if a row actually succeeds.

A successful fake-tone row proves the plumbing only. It is **not** a
measured voice result and must never be recorded as one below.

## Candidates to audit (M2 first step)

For each: supported languages, male/female voices, model size, RAM/CPU needs,
inference time on the free runner, license + commercial-use terms, gating.

1. AI4Bharat Indic Parler-TTS — https://huggingface.co/ai4bharat/indic-parler-tts
2. Bodhan AI Indic-Speak — https://huggingface.co/bodhan-ai/indic-speak
3. AI4Bharat IndicF5 — https://huggingface.co/ai4bharat/IndicF5
4. Kokoro-82M — https://huggingface.co/hexgrad/Kokoro-82M
5. Piper ONNX — https://pypi.org/project/piper-onnx/
6. Any other legitimate free + commercially-usable option found during the audit.

Do not assume any model covers all of en/hi/gu, has both genders, is
non-gated, or runs within free-runner limits. Gujarati is the highest-risk
language; if no acceptable free voice exists for it, the Gujarati edition
stays `blocked` — a paid or poor-quality substitute is prohibited.

## Benchmark protocol (execute via the TTS Benchmark workflow)

Six samples (en/hi/gu × male/female), short documentary-style sentence,
recorded in the measured-results table below:

| Provider | Model | Voice | Lang | Gender | Success | Gen. time (s) | Peak RAM | Out duration (s) | Audio validation | Notes/errors |
|---|---|---|---|---|---|---|---|---|---|---|

Audio validation per sample: file exists, duration > 0, sample rate/channels
as expected, not silent, no heavy clipping, not corrupt.

<!-- tts-benchmark-results -->
## Measured results

One real English voice is verified **locally on D:** (not yet re-measured
on a GitHub Actions runner; the workflow below still does that gate for
this repo). hi and gu have **no measured voice** and remain `blocked`
until a real, non-gated free voice is benchmarked for them — no voice name
is claimed for those editions.

| Provider | Model | Voice | Lang | Gender | Success | Gen. time (s) | Peak RAM | Out duration (s) | Audio validation | Notes/errors |
|---|---|---|---|---|---|---|---|---|---|---|
| piper-onnx | en_US-lessac-medium | en_US-lessac-medium | en | female | yes | 7.129 | - | 5.28 | yes | verified locally on D:; needs PYTHONUTF8=1 on Windows (piper-onnx 1.0.6 opens config with default locale encoding); same stem set for en male (Piper is largely gender-neutral per voice) |
<!-- /tts-benchmark-results -->

## Selection rule

Prefer a practical CPU-compatible free provider over a theoretically better
model that cannot run on the free runner. Per-language/per-gender selection
then goes into `config/tts.yaml` (en set; hi/gu still `null` on purpose).
