"""OpenRouter free-only adapter.

Hard rules: model ids must be `:free` variants (checked client-side before
any call), the API key comes from OPENROUTER_API_KEY and is never logged,
retries apply only to 429/5xx with exponential backoff, and there is no
paid fallback — exhaustion raises ProviderUnavailable.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import ValidationError

from youtube_factory.common.errors import (
    PaidServiceBlocked,
    ProviderUnavailable,
    ValidationIssue,
)
from youtube_factory.common.logging import redact
from youtube_factory.providers.ai.base import CompletionResult
from youtube_factory.research.reports import ResearchReport
from youtube_factory.scripting.humanize import humanize_script
from youtube_factory.scripting.scripts import Scene, Script

logger = logging.getLogger(__name__)
API_BASE = "https://openrouter.ai/api/v1"


def _coerce_scene(raw: object) -> Scene:
    """Normalize one model-produced scene into a ``Scene``.

    LLMs slip ``id: 1`` (int) or ``claim_refs: "c1"`` (bare string) into
    their JSON; coerce the harmless cases and raise ``ValidationIssue`` on
    the rest instead of crashing with a raw pydantic traceback.
    """
    if not isinstance(raw, dict):
        raise ValidationIssue(f"scene entry must be an object, got: {raw!r}")
    data: dict[str, Any] = dict(raw)
    for key in ("id", "narration", "visual_direction", "narration_direction"):
        val = data.get(key)
        if val is None:
            data.pop(key, None)  # fall back to the model default where possible
        elif not isinstance(val, str):
            data[key] = str(val)
    refs = data.get("claim_refs")
    if refs is None:
        data.pop("claim_refs", None)
    elif isinstance(refs, str):
        data["claim_refs"] = [refs]
    elif isinstance(refs, list):
        data["claim_refs"] = [str(r) for r in refs]
    else:
        raise ValidationIssue(f"scene claim_refs must be a list, got: {refs!r}")
    try:
        return Scene(**data)
    except ValidationError as exc:
        raise ValidationIssue(f"invalid scene from model: {exc}") from exc


class OpenRouterProvider:
    name = "openrouter"

    def __init__(self, api_key: str | None = None, models: list[str] | None = None,
                 client: httpx.Client | None = None, max_retries: int = 5,
                 timeout: float = 60.0, sleeper: Callable[[float], None] = time.sleep):
        self.api_key = api_key if api_key is not None else os.environ.get("OPENROUTER_API_KEY", "")
        self.models = models or []
        if not self.models:
            raise ProviderUnavailable("no OpenRouter model configured (config must list free models only)")
        for model in self.models:
            if not model.endswith(":free"):
                raise PaidServiceBlocked(
                    f"model '{model}' is not a :free variant; zero-cost policy blocks paid models")
        if not self.api_key:
            raise ProviderUnavailable(
                "OPENROUTER_API_KEY is not set (GitHub Secret required); refusing paid fallback")
        self.max_retries = max_retries
        self.timeout = timeout
        self.sleeper = sleeper
        self._client = client or httpx.Client(timeout=timeout)
        self._owns_client = client is None

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def list_free_models(self) -> list[str]:
        """Query the public model list; keep only free variants."""
        resp = self._client.get(f"{API_BASE}/models", headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        ids: list[str] = []
        for item in resp.json().get("data", []):
            pricing = item.get("pricing", {})
            if item.get("id", "").endswith(":free") or (
                pricing.get("prompt") in ("0", 0) and pricing.get("completion") in ("0", 0)
            ):
                ids.append(item["id"])
        return ids

    def complete_json(self, prompt: str) -> CompletionResult:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            # Cycle configured models across attempts: free-tier ids rotate
            # off OpenRouter, so a dead first entry must fail over, not block.
            model = self.models[attempt % len(self.models)]
            resp: httpx.Response | None = None
            try:
                resp = self._client.post(
                    f"{API_BASE}/chat/completions",
                    headers=self._headers(),
                    json={"model": model,
                          "messages": [{"role": "user", "content": prompt}],
                          "response_format": {"type": "json_object"}},
                    timeout=self.timeout,
                )
                if resp.status_code == 429 or resp.status_code >= 500:
                    # Preserve the provider's own reason (rate limit window vs
                    # outage) — str(HTTPStatusError) drops the body.
                    raise ProviderUnavailable(
                        f"provider busy (HTTP {resp.status_code}): "
                        f"{redact(resp.text[:300])}"
                    )
                resp.raise_for_status()
                payload: dict[str, Any] = resp.json()
                content = payload["choices"][0]["message"]["content"]
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ProviderUnavailable("provider returned non-object JSON")
                usage = {k: int(v) for k, v in (payload.get("usage") or {}).items()
                         if isinstance(v, int)}
                logger.info("openrouter usage model=%s usage=%s", model, usage)
                return CompletionResult(data=data, model=model, usage=usage)
            except (ProviderUnavailable, httpx.HTTPStatusError, httpx.HTTPError, json.JSONDecodeError, KeyError) as e:
                last_error = e
                if attempt < self.max_retries:
                    self.sleeper(self._backoff_seconds(attempt, resp))
                    continue
                raise ProviderUnavailable(
                    f"OpenRouter request failed after retries: {redact(str(e))}") from e
        raise ProviderUnavailable(f"OpenRouter request failed: {redact(str(last_error))}")

    @staticmethod
    def _backoff_seconds(attempt: int, resp: httpx.Response | None) -> float:
        """Spread retries across rate-limit windows instead of burning the
        budget inside one.

        Free-tier 429s carry tiny ``Retry-After`` values that would re-hit the
        same window, so 429 waits get a 15s/30s/45s/60s floor (Retry-After is
        honored only when longer). Other errors keep plain 5s..60s exponential.
        """
        if resp is not None and resp.status_code == 429:
            floor = min(60.0, 15.0 * (attempt + 1))
            retry_after = resp.headers.get("retry-after")
            if retry_after:
                try:
                    return max(floor, min(120.0, float(retry_after)))
                except ValueError:
                    pass
            return floor
        return min(60.0, 5.0 * (2 ** attempt))

    def build_script(self, report: ResearchReport, language: str, fmt: str) -> Script:
        included = [c for c in report.claims if c.include]
        prompt = (
            "Write an original documentary script as JSON with keys: title, hook, intro, "
            "scenes (list of {id, narration, visual_direction, narration_direction, claim_refs}), "
            "ending, cta. Use this language naturally (not literal translation): "
            f"{language}. Format: {fmt}. Topic: {report.title}. "
            "Use ONLY these verified claims: " +
            "; ".join(f"[{c.id}] {c.text}" for c in included)
        )
        result = self.complete_json(prompt)
        d = result.data
        raw_scenes = d.get("scenes", [])
        if not isinstance(raw_scenes, list) or not raw_scenes:
            raise ValidationIssue(
                f"model returned no scenes for topic {report.topic_slug!r}"
            )
        try:
            script = Script(
                topic_slug=report.topic_slug, language=language, fmt=fmt,
                title=str(d.get("title") or report.title), hook=str(d.get("hook") or ""),
                intro=str(d.get("intro") or ""),
                scenes=[_coerce_scene(s) for s in raw_scenes],
                ending=str(d.get("ending") or ""), cta=str(d.get("cta") or ""),
                sources=[s.url for s in report.sources], provider="openrouter",
            )
        except ValidationError as exc:
            raise ValidationIssue(
                f"model returned invalid script for {report.topic_slug!r}: {exc}"
            ) from exc
        script.estimated_duration_seconds = script.estimate_duration()
        return humanize_script(self, script)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
