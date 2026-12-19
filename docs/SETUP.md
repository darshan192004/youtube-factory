# Setup

Local machine needs only Python ≥3.11 and Git. **No FFmpeg, no rendering, no
model downloads locally** — production runs in GitHub Actions.

## 1. Local sanity check

```powershell
python -m pip install -e ".[dev]"
python scripts/validate_config.py
python scripts/run_local_test.py
python -m pytest
python -m ruff check .
```

`run_local_test.py` generates the synthetic sample records under `content/`
using the mock AI provider. Expected: tests pass, config prints OK.

## 1a. Local dependency location (this machine)

System Python lives on C: and C: is nearly full, so machine-local packages
(Pillow, imageio-ffmpeg) were installed with
`pip install --target D:\opencode-deps\pkg ...` — **do not `pip install`
into the C: system Python**. `tests/conftest.py` adds `D:\opencode-deps\pkg`
(and repo-local `.local-deps/`) to `sys.path` when present; CI installs
everything from `pyproject.toml` normally. Set `TEMP`/`TMP` to
`D:\Youtube-automation\.tmp-workspace` for local test runs. For local
`run_production.py` renders also set
`FFMPEG_BINARY=D:\opencode-deps\pkg\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe`
(CI runners have ffmpeg/ffprobe on PATH; tests find the binary via conftest).

## 1b. Pre-commit verification hooks (recommended)

Hooks are local-only (no third-party hook repos): ruff + config validation +
secret scan run at commit time; the full pytest suite runs at pre-push time,
so unverified code cannot be pushed.

```powershell
pre-commit install                          # pre-commit stage
pre-commit install --hook-type pre-push     # pre-push stage (pytest)
pre-commit run --all-files                  # verify the whole repo now
```

## 2. GitHub repository

1. Create a **public** repository (standard Actions runners are free for public repos) and push this code.
2. Settings → Secrets and variables → Actions: add secrets per `docs/SECRETS.md` (only `OPENROUTER_API_KEY` is relevant at M1; YouTube secrets arrive at M4).
3. Actions tab: CI (`ci.yml`) runs on push/PR. `research.yml` runs daily 02:30 UTC (08:00 IST) and on manual dispatch; it commits text records back with `[skip ci]`.
4. After the first green CI run, pin third-party actions (`actions/checkout`, `actions/setup-python`) to full commit SHAs — see the comment in `ci.yml`. Do not invent SHAs.

## 3. Feeds for real research (optional)

`config/topics.yaml` → `topics.rss_feeds: [...]` — add polite public RSS/Atom
feed URLs. Empty list ⇒ research workflow is a logged no-op. Categories,
daily/weekly counts, minimum score, duplicate window are all in the same file.

## 4. Enabling real AI scripts

Provide `OPENROUTER_API_KEY` as a GitHub Secret and ensure the configured
model list contains only `:free` variants (the adapter enforces this).
Without a key, runs use the mock provider in tests/local synthetic runs and
stop cleanly in production configuration.

## 5. YouTube (M4 gate — later)

`scripts/authorize_youtube.py` currently prints the future procedure and
exits blocked. At M4: create a Google Cloud project, enable YouTube Data
API v3, complete the one-time OAuth on your machine, and store the refresh
token **only** in GitHub Secrets. Keep `publishing.enabled: false` and
`initial_privacy: private` until private test uploads pass QC.
