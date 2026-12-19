# Operations

## Monitoring the automation

- **Actions tab** — `CI`, `research` (daily 02:30 UTC = 08:00 IST). M3–M5 workflows are dispatch-only placeholders that fail loudly until implemented; that is intentional.
- **Git history** — every text record change is a commit (`research: …`, `content: …`, `publish: …`). `git log --follow -- content/scripts/hi/<slug>.md` audits any script.
- **Records** — `content/topics/` (candidates+scores), `content/research/` (claim ledgers), `content/scripts/{en,hi,gu}/`, `records/production|publishing|analytics|failures/` (M3+ populate the latter ones).

## Pause / resume

- Pause all: Actions → ⋯ → Disable workflow (per workflow), or push with `publishing.enabled: false`.
- Research-only pause: disable `research.yml`; existing records remain.

## Retention

Text records are small; if analytics snapshots (M5) grow the repo noticeably,
prune by year into a single aggregated CSV and keep raw snapshots for the
last N months. Never rewrite/force-push history automatically.

## Failure triage

1. Check the run's failed step; errors are redacted and record the stage + status (`blocked`, `waiting_for_quota`, `waiting_for_credentials`, `failed`, `partially_published`).
2. Reproduce locally at the same stage: `python scripts/validate_config.py`, `python -m pytest -q`.
3. Quota/provider blocks resolve by waiting for the next scheduled run — do not "fix" them with paid tiers.

## Milestone gates (do not skip)

M1 scripts → M2 TTS benchmark pass per language → M3 render+QC pass per language → M4 private upload verified → enable automatic publication explicitly in config.
