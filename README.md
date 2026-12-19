# youtube-factory

A **zero-cost, fully automated multilingual YouTube content factory** for English (`en`), Hindi (`hi`), and Gujarati (`gu`). Production runs entirely in **GitHub Actions**; this Git repository is the permanent home for text records only (topics, research, scripts, metadata, publishing/analytics records). All media (audio/video/images) is temporary on the runner and deleted after upload — never committed.

> **Status: M0+M1 implemented and tested.** Foundation (config, zero-cost guard, Git record store, cleanup, logging/redaction, CI) plus topic discovery/scoring, research claim ledgers, and per-language script generation with a mock AI provider (CI) and an OpenRouter **free-only** adapter. TTS (M2), rendering (M3), YouTube publishing (M4), and analytics (M5) are **not yet implemented** — see the milestone table below. Nothing publishes anything today, and publishing defaults are `enabled: false`, `private`.

## Non-negotiable rules

- **Zero cost:** no paid services, no paid API credits, no paid TTS/rendering, no paid fallbacks — ever. If a free quota is exhausted, workflows stop and record why. See `docs/COST_POLICY.md`.
- **Git is storage:** JSON/YAML/Markdown/CSV text records committed to this repo. No databases, no object storage.
- **Temporary media only:** MP4/WAV/images/subtitles/models exist only on the Actions runner, cleaned with `if: always()` semantics (`TemporaryWorkspace`).
- **No local rendering:** your Windows PC is for setup/development only.

## Architecture

```
GitHub Actions (production)
  research.yml (daily 02:30 UTC = 08:00 IST) → discovery → dedupe → scoring → Git records
  production.yml (M3, pending) → scripts → TTS → visuals → FFmpeg → QC
  publish.yml (M4, pending) → idempotent YouTube upload (private first)
  analytics.yml (M5, pending) → snapshots → improvement notes

Local (this repo)
  config/        YAML settings (validated; zero-cost violations rejected)
  content/       topics/, research/, scripts/{en,hi,gu}/, metadata/  (text, in Git)
  records/       production/, publishing/, analytics/, failures/     (text, in Git)
  src/youtube_factory/
    common/      errors, redacting logging, slugs, statuses
    config/      settings loading + zero-cost policy validation
    discovery/   RSS + Wikipedia topic candidates
    scoring/     dedupe (Jaccard) + explainable 0–100 scoring (proxy metrics labelled)
    research/    claim ledger; included claims must cite recorded sources
    scripting/   per-language Script schema (JSON + Markdown), format selection
    providers/ai mock (offline/CI) + OpenRouter free-only adapter
    providers/tts, providers/visuals, youtube/, analytics/ …  M2–M5 stubs
    storage/     RecordStore (refuses media files and secret-like keys)
    cleanup/     TemporaryWorkspace (always-cleanup, path-confined)
  scripts/       validate_config, run_local_test (synthetic pipeline), run_research,
                 check_no_secrets, authorize_youtube (M4 instructions; not implemented)
  tests/         unit + integration tests (synthetic topic, all 3 languages)
```

## Milestones

| Milestone | Scope | State |
|---|---|---|
| M0 | Repo, config validation, zero-cost guard, Git store, cleanup, logging, CI, tests | ✅ implemented + tested |
| M1 | Discovery, dedupe/scoring, claim ledger, scripts en/hi/gu, AI provider abstraction | ✅ implemented + tested (mock AI; OpenRouter adapter transport-tested, no live key yet) |
| M2 | TTS benchmark on runner (Piper/Kokoro/Indic…) → per-language voices | ⏳ pending — interface/docs ready, no voice selected |
| M3 | Procedural visuals, FFmpeg render, subtitles, thumbnails, QC | ⏳ pending |
| M4 | YouTube OAuth + idempotent private upload | ⏳ pending (blocked on your credentials at that gate) |
| M5 | Analytics snapshots + improvement notes | ⏳ pending |

## Quick start (local, no rendering)

```powershell
python -m pip install -e ".[dev]"
python scripts/validate_config.py
python scripts/run_local_test.py   # writes the synthetic sample under content/
python -m pytest                   # full test suite
python -m ruff check .
```

`run_local_test.py` uses the **mock** AI provider on a synthetic topic ("Why the Sky Is Blue", example.org sources). It proves routing/schemas only — never publish mock output.

## Real AI scripts (M1, optional)

Set `OPENROUTER_API_KEY` (free tier) in GitHub Secrets — never in source or chat. The configured model list in code/config must contain only `:free` variants; the adapter refuses anything else and has no paid fallback. See `docs/SECRETS.md`.

## Scheduling (once M2–M5 land)

- Research: daily via cron `30 2 * * *` UTC = 08:00 IST, plus manual dispatch.
- Bot commits carry `[skip ci]` and workflows check for changes first, so automation cannot loop itself.
- Pause everything: disable the workflows in the GitHub Actions tab (or set `publishing.enabled: false`). Resume by re-enabling.

## Docs

`docs/ARCHITECTURE.md` · `docs/SETUP.md` · `docs/SECRETS.md` · `docs/COST_POLICY.md` · `docs/TTS_BENCHMARK.md` · `docs/TROUBLESHOOTING.md` · `docs/OPERATIONS.md`

## Changing things

- **TTS voices (M2):** `config/tts.yaml` maps language×gender → voice; only voices that passed the runner benchmark in `docs/TTS_BENCHMARK.md` may be listed.
- **AI models:** OpenRouter adapter takes a model list; every entry must end in `:free`.
- **Publishing:** `config/settings.yaml` → `publishing:` (`enabled`, `initial_privacy`, `automatic_publication`). Keep private until private-test gate passes.
