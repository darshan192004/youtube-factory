# Architecture

## Principles

1. **Zero cost** — enforced by config validation and provider guards; no paid fallback path exists in code.
2. **Git is the database** — all durable state is text (JSON/YAML/MD/CSV) in this repo; history = Git history.
3. **Media is ephemeral** — generated on the Actions runner inside a `TemporaryWorkspace`, deleted on success and failure; workflow artifacts never carry media.
4. **Provider seams** — AI (`providers/ai`), TTS (`providers/tts`), visuals (`providers/visuals`), YouTube, analytics are interfaces; swapping an implementation must not touch the pipeline.
5. **Per-language independence** — en/hi/gu have separate scripts, narration, subtitles, metadata, uploads, analytics; one language failing never erases another's success.

## Pipeline stages

| Stage | Module | State |
|---|---|---|
| A Discovery | `discovery/` (RSS, Wikipedia OpenSearch parsers) | ✅ M1 |
| B Scoring | `scoring/` — dedupe by slug + title-token Jaccard ≥0.8; weighted 0–100 score; proxy metrics labelled as estimates | ✅ M1 |
| C Selection | `scoring.select_topic` — highest eligible ≥ `minimum_topic_score`, else none (wait for next run) | ✅ M1 |
| D Research | `research/` claim ledger; included claims must cite recorded sources or validation fails | ✅ M1 |
| E Format | `scripting.choose_format` — Shorts-first; complex topics → long-form (5–10 min target) | ✅ M1 |
| F Scripts | `scripting/` Script schema → JSON + Markdown per language; claim-ref traceability | ✅ M1 |
| G AI | `providers/ai/` MockAIProvider (offline) + OpenRouter free-only (rejects non-`:free` models, backoff, usage logging) | ✅ M1 |
| H TTS | `providers/tts` + `audio/` WAV validation/concat | ✅ M2 (fake double tested; Piper adapter; voices gated on benchmark listening) |
| I Visuals | `providers/visuals` procedural Pillow scenes/charts/timelines | ✅ M3 |
| J Render | `rendering/` FFmpeg (H.264/AAC, faststart) + ffprobe QC | ✅ M3 |
| K Music/SFX | licensed/public-domain/generated only, ducked — **not yet wired** (renders are narration-only until a licensed bed is added) | ⏳ partial |
| L Subtitles | per-language SRT/VTT + burn-in; Noto fonts installed on runner | ✅ M3 |
| M Thumbnails | `thumbnails/` original graphics, QC-checked size/non-blank | ✅ M3 |
| N Metadata | `youtube/metadata.py` localized builder; scripts stored in Git | ✅ M3/M4 |
| O Publish | `youtube/` Data API v3 resumable + idempotent publishing records | ✅ M4 (credentials-gated) |
| P Analytics | `analytics/` snapshots + insights; no auto-delete/auto-overfit | ✅ M5 (credentials-gated) |

## Data flow (M1, implemented)

```
RSS/Wikipedia payload ──► TopicCandidate ──► dedupe ──► score (0–100, explained)
  ──► select (≥ minimum) ──► ResearchReport (claim ledger, validated)
  ──► AIProvider.build_script(report, lang, fmt) ×3 ──► validate_script
  ──► RecordStore → content/topics/*.json, content/research/*.json,
                    content/scripts/{en,hi,gu}/<slug>.{json,md}
```

## Failure model

Statuses: `pending, running, completed, failed, blocked, waiting_for_quota,
waiting_for_credentials, awaiting_approval, partially_published`.
Partial per-language failure is recorded per language; retries resume only
the missing edition and never re-upload a succeeded one. QC failure blocks
publishing. Quota exhaustion stops cleanly — never escalates to a paid tier.
