"""One-time local YouTube OAuth flow. Run manually; never prints token values.

Reads YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET from the environment, prints
the consent URL, asks you to paste the returned authorization code, exchanges
it for tokens, and tells you which GitHub Secrets to store. Token values
themselves are never printed by this script.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import httpx

from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.youtube import build_authorization_url, exchange_code

REDIRECT_URI = "http://localhost:8080/"
SECRET_NAMES = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")


def _extract_code(pasted: str) -> str:
    """Accept either the bare code or the full localhost redirect URL containing it."""
    text = pasted.strip()
    if text.startswith(("http://", "https://")):
        query = parse_qs(urlparse(text).query)
        codes = query.get("code")
        if codes:
            return codes[0]
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="One-time local YouTube OAuth authorization.")
    parser.add_argument(
        "--print-url-only",
        action="store_true",
        help="print the authorization URL and exit (no code prompt, no token exchange)",
    )
    parser.add_argument(
        "--language",
        choices=["en", "hi", "gu"],
        default="en",
        help="which language channel to authorize (en/hi/gu Brand Account channels)",
    )
    args = parser.parse_args(argv)

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    values = {"YOUTUBE_CLIENT_ID": client_id, "YOUTUBE_CLIENT_SECRET": client_secret}
    missing = [name for name in SECRET_NAMES if not values[name]]
    if missing:
        print("Missing required environment variable(s): " + ", ".join(missing))
        print("Set them in your shell before running this script, for example:")
        for name in missing:
            print(f"  set {name}   (Windows cmd)  /  export {name}=...  (PowerShell/bash)")
        print("Never write these values into source files, logs, or chat.")
        return 2

    url = build_authorization_url(client_id, REDIRECT_URI)
    if args.print_url_only:
        print(url)
        return 0

    print(f"Open this URL in your browser and approve access for the {args.language.upper()} "
          "factory channel (select that Brand Account channel in the account picker):")
    print(url)
    print()
    print("After approving, the browser redirects to the localhost address above.")
    print("Copy the 'code' value from the address bar (or paste the whole redirected")
    print("URL) and paste it below. The code itself is not printed back by this script.")
    pasted = input("Authorization code: ")
    code = _extract_code(pasted)
    if not code:
        print("No authorization code provided; aborting.")
        return 2

    try:
        with httpx.Client(timeout=30) as client:
            tokens = exchange_code(client, client_id, client_secret, code, REDIRECT_URI)
    except ProviderUnavailable as e:
        print(f"Token exchange failed: {e}")
        return 1

    print(f"refresh token received: {'yes' if tokens.refresh_token else 'no'}")
    if not tokens.refresh_token:
        print(
            "No refresh token was issued. Revoke the app's access at "
            "myaccount.google.com/permissions and run this script again "
            "(the authorization URL already requests prompt=consent)."
        )
        return 1

    # Persist to a gitignored local file so the user can copy values into
    # GitHub Secrets. Values are never printed to the terminal/log. Existing
    # entries are preserved (run once per language channel).
    local_env = Path(__file__).resolve().parents[1] / ".env.local"
    entries: dict[str, str] = {}
    if local_env.exists():
        for line in local_env.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                entries[key.strip()] = value.strip()
    token_name = f"YOUTUBE_REFRESH_TOKEN_{args.language.upper()}"
    entries["YOUTUBE_CLIENT_ID"] = client_id
    entries["YOUTUBE_CLIENT_SECRET"] = client_secret
    entries[token_name] = tokens.refresh_token or ""
    if args.language == "en":
        entries["YOUTUBE_REFRESH_TOKEN"] = tokens.refresh_token or ""
    local_env.write_text(
        "".join(f"{k}={v}\n" for k, v in entries.items()), encoding="utf-8"
    )
    print()
    print("Done. Token values were NOT printed above; they were written to .env.local")
    print("(gitignored — never commit it). Next:")
    print("  1. Open https://github.com/darshan192004/youtube-factory/settings/secrets/actions")
    print(f"  2. Add YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, {token_name}")
    print("     using the values from .env.local (repeat authorize per language).")
    print("  3. Delete .env.local from this machine when all three are stored.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
