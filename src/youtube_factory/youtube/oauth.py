"""Google OAuth2 helpers for the YouTube lane. Secret values are never logged or echoed."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

import httpx

from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.common.logging import redact

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


@dataclass
class TokenSet:
    access_token: str
    refresh_token: str | None = None
    expires_in: int | None = None
    scope: str = ""
    obtained_at: float | None = field(default=None, compare=False, repr=False)

    def expired(self, now: float | datetime | None = None, *, skew_seconds: float = 60) -> bool:
        """True when this access token is expired (or within ``skew_seconds`` of it)."""
        if self.expires_in is None or self.obtained_at is None:
            return False
        if now is None:
            current = time.time()
        elif isinstance(now, datetime):
            current = now.timestamp()
        else:
            current = float(now)
        return current >= self.obtained_at + self.expires_in - skew_seconds


def build_authorization_url(
    client_id: str,
    redirect_uri: str,
    scopes: list[str] = SCOPES,
    state: str | None = None,
) -> str:
    """Build the consent URL. ``prompt=consent`` + ``access_type=offline`` yield a refresh token."""
    params: list[tuple[str, str]] = [
        ("client_id", client_id),
        ("redirect_uri", redirect_uri),
        ("response_type", "code"),
        ("scope", " ".join(scopes)),
        ("access_type", "offline"),
        ("prompt", "consent"),
    ]
    if state is not None:
        params.append(("state", state))
    return f"{AUTHORIZATION_URL}?{urlencode(params)}"


def _scrub(text: str, secret_values: list[str]) -> str:
    out = text
    for value in secret_values:
        if value:
            out = out.replace(value, "[REDACTED]")
    return redact(out)


def _error_detail(response: httpx.Response, secret_values: list[str]) -> str:
    detail = ""
    try:
        payload: Any = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        parts = [str(payload.get("error", "")), str(payload.get("error_description", ""))]
        detail = " ".join(p for p in parts if p)
        if not detail:
            err = payload.get("error")
            if isinstance(err, dict):
                detail = str(err.get("message", ""))
    if not detail:
        detail = (response.text or "")[:200]
    return _scrub(detail, secret_values)


def _parse_token_response(response: httpx.Response, secret_values: list[str]) -> TokenSet:
    if response.status_code != 200:
        detail = _error_detail(response, secret_values)
        hint = f": {detail}" if detail else ""
        raise ProviderUnavailable(
            f"token endpoint returned HTTP {response.status_code}{hint}"
        )
    try:
        payload: Any = response.json()
    except ValueError as e:
        raise ProviderUnavailable("token endpoint returned a non-JSON response") from e
    if not isinstance(payload, dict) or not payload.get("access_token"):
        detail = _error_detail(response, secret_values)
        hint = f": {detail}" if detail else ""
        raise ProviderUnavailable(f"token endpoint response missing access_token{hint}")
    expires = payload.get("expires_in")
    return TokenSet(
        access_token=str(payload["access_token"]),
        refresh_token=str(payload["refresh_token"]) if payload.get("refresh_token") else None,
        expires_in=int(expires) if isinstance(expires, (int, float)) else None,
        scope=str(payload.get("scope") or ""),
        obtained_at=time.time(),
    )


def _token_request(
    client: httpx.Client, data: dict[str, str], secret_values: list[str]
) -> TokenSet:
    try:
        response = client.post(
            TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except httpx.HTTPError as e:
        raise ProviderUnavailable(
            f"token request failed: {_scrub(str(e), secret_values)}"
        ) from e
    return _parse_token_response(response, secret_values)


def exchange_code(
    client: httpx.Client,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
) -> TokenSet:
    """Exchange an authorization ``code`` for tokens (form-encoded POST)."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
    }
    return _token_request(client, data, [client_secret, code])


def refresh_access_token(
    client: httpx.Client,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> TokenSet:
    """Mint a fresh access token from a refresh token (form-encoded POST)."""
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    try:
        response = client.post(
            TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except httpx.HTTPError as e:
        raise ProviderUnavailable(
            f"token refresh failed: {_scrub(str(e), [client_secret, refresh_token])}"
        ) from e
    return _parse_token_response(response, [client_secret, refresh_token])
