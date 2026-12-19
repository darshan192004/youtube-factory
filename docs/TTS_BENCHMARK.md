# TTS benchmark — status: NOT YET RUN (M2 pending)

No TTS provider has been selected and **no voice names are claimed anywhere
in this repo** until the benchmark below has actually run on a GitHub
Actions runner. Inventing voices/models here would be a defect.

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

## Benchmark protocol (to execute in M2)

Six samples (en/hi/gu × male/female), short documentary-style sentence,
recorded in a results table added to this file:

| Provider | Model | Voice | Lang | Gender | Success | Gen. time (s) | Peak RAM | Out duration (s) | Audio validation | Notes/errors |
|---|---|---|---|---|---|---|---|---|---|---|

Audio validation per sample: file exists, duration > 0, sample rate/channels
as expected, not silent, no heavy clipping, not corrupt.

## Selection rule

Prefer a practical CPU-compatible free provider over a theoretically better
model that cannot run on the free runner. Per-language/per-gender selection
then goes into `config/tts.yaml` (currently all `null` on purpose).
