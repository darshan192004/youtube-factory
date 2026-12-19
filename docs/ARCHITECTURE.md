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
| H TTS | `providers/tts` | ⏳ M2 (benchmark-first; see `TTS_BENCHMARK.md`) |
| I Visuals | `providers/visuals` (procedural PIL/SVG/FFmpeg first; HyperFrames/Brag only after audit) | ⏳ M3 |
| J Render | FFmpeg on runner; H.264/AAC; 1080×1920 Shorts / 1920×1080 long-form; QC-gated | ⏳ M3 |
| K Music/SFX | licensed/public-domain/generated only, ducked under narration | ⏳ M3 |
| L Subtitles | per-language SRT/VTT/embedded; Devanagari + Gujarati fonts on runner | ⏳ M3 |
| M Thumbnails | original graphics, per-language text, validated | ⏳ M3 |
| N Metadata | independently localized per language, stored in Git | ⏳ M3 (schema hooks in M1 scripts) |
| O Publish | YouTube Data API v3, OAuth2, resumable, idempotent via production ID + publishing record | ⏳ M4 |
| P Analytics | snapshots where API/scopes permit; no auto-delete/auto-overfit | ⏳ M5 |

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
