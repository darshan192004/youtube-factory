"""Print the future (M4) YouTube OAuth procedure. Not implemented in M0+M1."""

from __future__ import annotations

STEPS: tuple[str, ...] = (
    (
        "Create a Google Cloud project for this factory (separate from personal "
        "projects, so quota and credentials stay auditable)."
    ),
    "Enable the YouTube Data API v3 for that project.",
    (
        "Configure the OAuth consent screen for the project and add only the "
        "account(s) you authorise as test users while publishing is private."
    ),
    (
        "Create an OAuth 2.0 Client ID of type Desktop app. Keep the downloaded "
        "client credentials file local only; never commit it."
    ),
    (
        "In M4 (not yet implemented), run the local OAuth flow from this machine "
        "to obtain a refresh token. This script does not prompt for or accept "
        "any secret on stdin."
    ),
    (
        "Store the resulting credentials only in GitHub Actions secrets "
        "(repo Settings > Secrets and variables > Actions): "
        "YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, and YOUTUBE_REFRESH_TOKEN. "
        "Never put them in source files, logs, chat, or Git history."
    ),
    (
        "Keep publishing disabled and private per config until the M4 private-"
        "upload test passes quality checks: publishing.enabled stays false, "
        "initial_privacy stays private, and automatic_publication stays false."
    ),
)


def main() -> int:
    """Print the future M4 procedure and exit 2 (blocked, by design)."""
    print("YouTube authorization is not implemented yet.")
    print()
    print("Future procedure (M4):")
    for number, step in enumerate(STEPS, start=1):
        print(f"  {number}. {step}")
    print()
    print("BLOCKED (M4): not implemented in M0+M1")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
