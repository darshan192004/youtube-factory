# Cost policy — zero cost, no exceptions

This system must never subscribe to, start, or silently fall back to any paid
service. If a free allowance is exhausted, the workflow stops, records the
reason (`waiting_for_quota` / `blocked`), and waits for the next run.

## Enforced in code

`config/settings.py` rejects configuration where `budget.allow_paid_services`,
`budget.allow_paid_fallbacks` is true, `budget.mode != zero_cost_only`, or
`stop_on_quota_exhaustion` is false. Storage-type violations (external DB,
object storage, permanent media) are likewise rejected. The OpenRouter
adapter rejects any model id not ending in `:free` before making a call.

## Component-by-component

| Component | Free route used | Can become unavailable / limited |
|---|---|---|
| CI + production compute | GitHub Actions standard runners on a **public** repo | Free-tier rules can change; long renders may hit job timeouts (6h) — not guaranteed. Private repos consume included minutes. |
| AI (scripts/research) | OpenRouter **free models only** (`:free`) | Free models rotate/disappear; rate limits apply. No key configured ⇒ mock provider (CI/synthetic) or a hard stop, never a paid model. |
| TTS | *(M2)* benchmark-first: Piper ONNX / Kokoro / AI4Bharat Indic models, license-checked | Gated models need access approval; Indic models may exceed free-runner RAM/CPU; Gujarati voices may simply not exist ⇒ language stays `blocked`. |
| Visuals/images | *(M3)* procedural PIL/SVG/FFmpeg + Wikimedia Commons / public-domain assets with license ledger | No suitable licensed asset ⇒ original graphic or no publish; never unlicensed stock. |
| Music/SFX | *(M3)* public-domain or programmatically generated audio only | If nothing suitable is licensed, publish without music. |
| Video hosting | YouTube Data API v3 (free) | Default quota ≈10,000 units/day; one upload ≈1,600 units ⇒ roughly 6 uploads/day before a quota audit. |
| Fonts | Open-license system fonts installed on the runner (e.g. Noto family) | Missing Devanagari/Gujarati glyphs fail subtitle QC rather than rendering tofu. |
| Storage/records | This Git repository (text only) | Repo growth from analytics snapshots — retention policy in `docs/OPERATIONS.md`. |

## Explicitly prohibited

AWS/Azure/GCP paid products, Cloudflare D1/R2, Firebase, Supabase, Redis,
PostgreSQL/MongoDB, Hugging Face paid GPU jobs, paid TTS/image services,
paid stock subscriptions, external rendering services, and any "temporary"
paid fallback. There is no billing configuration anywhere in this codebase.
