# Troubleshooting

## Config errors (`ConfigError`)

- "allow_paid_services must be false" — the zero-cost guard worked. Revert paid flags; there is no override by design.
- "unsupported language(s)" — only `en`, `hi`, `gu` are supported; each language needs its own script/narration/subtitles/upload.
- `scripts/validate_config.py` prints the first validation problem; fix YAML under `config/` and re-run.

## Tests

- `ModuleNotFoundError: youtube_factory` — run from repo root (`python -m pytest` uses `pythonpath=["src"]` from `pyproject.toml`), or `pip install -e ".[dev]"`.
- OpenRouter tests use an injected `httpx.MockTransport` — no network/key needed.

## OpenRouter

- `PaidServiceBlocked` — a configured model doesn't end in `:free`. Remove it; the system will never use a paid model.
- `ProviderUnavailable … OPENROUTER_API_KEY is not set` — add the free-tier key as a GitHub Secret (locally: env var). Never paste it into files/chat.
- HTTP 429/5xx — free-tier rate limits; the adapter backs off and retries, then stops and records the reason. Wait for the next run.

## Storage refusals (`StorageError`)

- Media suffix (`.mp4`, `.wav`, `.png`, …) — by design: media is temporary on the runner, never committed.
- Secret-like keys — records must never contain credentials; check what you're writing.
- Path escapes repo root — use repo-relative paths only.

## Research workflow does nothing

`topics.rss_feeds` empty in `config/topics.yaml` ⇒ logged no-op, exit 0. Add feeds (respecting publishers' terms/robots/rate limits) to enable discovery.

## Not yet implemented (expected blocks, not bugs)

- `scripts/authorize_youtube.py` exits 2 ("BLOCKED (M4)") until the publishing milestone.
- `production.yml` / `publish.yml` / `analytics.yml` fail with a "not implemented" error in M0+M1.
- `config/tts.yaml` voices are `null` until the M2 runner benchmark (`docs/TTS_BENCHMARK.md`) measures real candidates. Gujarati may remain blocked if no viable free voice exists.
