"""Build the YouTube Data API ``videos.insert`` body from a factory Script."""

from __future__ import annotations

import re
from typing import Any

from youtube_factory.scripting.scripts import Script

CATEGORY_ID_EDUCATION = "27"
TITLE_MAX_LENGTH = 100


def _tags(script: Script) -> list[str]:
    words = [w for w in re.split(r"[^0-9A-Za-z]+", script.topic_slug) if w]
    tags = list(words)
    if script.language and script.language not in tags:
        tags.append(script.language)
    return tags


def _description(script: Script) -> str:
    sections = [s.strip() for s in (script.hook, script.intro, script.ending) if s and s.strip()]
    if script.sources:
        sources_block = "Sources:\n" + "\n".join(f"- {url}" for url in script.sources)
        sections.append(sources_block)
    return "\n\n".join(sections)


def build_upload_metadata(script: Script, privacy: str = "private") -> dict[str, Any]:
    """Return ``{snippet, status}`` ready for the resumable-upload initiate POST."""
    return {
        "snippet": {
            "title": script.title[:TITLE_MAX_LENGTH],
            "description": _description(script),
            "tags": _tags(script),
            "categoryId": CATEGORY_ID_EDUCATION,
            "defaultLanguage": script.language,
            "defaultAudioLanguage": script.language,
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
