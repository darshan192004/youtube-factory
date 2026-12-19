# Secrets — GitHub Actions Secrets only

Never put credentials in source files, Git history, logs, or chat. The repo
may be public: assume everything committed can be read by anyone.

## Where to configure

GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**.

| Secret | Required when | Notes |
|---|---|---|
| `OPENROUTER_API_KEY` | Using the real OpenRouter adapter (M1+) | Free-tier key. Without it the adapter stops with a clear error; CI uses the mock provider instead. Never logged (redaction filter + tests). |
| `YOUTUBE_CLIENT_ID` | M4 publishing | From your Google Cloud OAuth client. Not used before M4. |
| `YOUTUBE_CLIENT_SECRET` | M4 publishing | Same flow. |
| `YOUTUBE_REFRESH_TOKEN_EN` / `_HI` / `_GU` | M4 publishing (one per language channel) | Produced by `scripts/authorize_youtube.py --language en|hi|gu` (run once per channel, selecting that Brand Account channel in the consent picker). Legacy `YOUTUBE_REFRESH_TOKEN` still works as the English fallback. |
| GitHub token | Committing records back | Use the built-in `GITHUB_TOKEN` (`permissions: contents: write` on research workflow). Do **not** store a PAT unless a documented limitation forces it. |
| `HF_TOKEN` | Only if an M2 TTS model proves gated | Add only after the M2 audit shows it is required. |

## Rules enforced in code

- `RecordStore` refuses to write any record containing secret-like keys
  (`api_key`, `refresh_token`, `client_secret`, …) at any nesting depth.
- `.gitignore` blocks `.env` files and all media; `scripts/check_no_secrets.py`
  runs in CI and fails the build on secret-like values.
- Log records pass through a redacting filter; exception messages must never
  embed credentials (API keys are read from env, and errors are redacted).
- OAuth credentials are never sent to any AI provider prompt.

## Rotating

Regenerate the value at the provider, update the GitHub Secret, re-run the
workflow. No code change needed. If a secret is ever committed by mistake:
rotate it immediately, then purge it from history manually — automation must
never force-push history on its own.
