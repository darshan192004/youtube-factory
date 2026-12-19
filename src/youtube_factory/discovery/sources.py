"""Offline-testable parsers for RSS 2.0/Atom-ish feeds and Wikipedia OpenSearch.

Fetching is deliberately left to callers (httpx with timeouts + rate limits);
these functions only turn already-fetched payloads into TopicCandidates.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

from youtube_factory.discovery.models import TopicCandidate


def _text(item: ET.Element, tag: str) -> str:
    el = item.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def parse_rss(xml_text: str, source_url: str, category: str) -> list[TopicCandidate]:
    root = ET.fromstring(xml_text)
    items: list[TopicCandidate] = []
    for item in root.iter("item"):
        title = _text(item, "title")
        link = _text(item, "link") or source_url
        if not title:
            continue
        items.append(TopicCandidate(
            title=title, category=category, sources=[link],
            signals={"search_interest_proxy": 50.0, "current_interest_proxy": 50.0},
        ))
    return items


def parse_open_deep_link_json(payload: Any, category: str) -> list[TopicCandidate]:
    """Wikipedia OpenSearch shape: [term, [titles], [descriptions], [urls]]."""
    if not (isinstance(payload, list) and len(payload) == 4):
        return []
    titles, urls = payload[1], payload[3]
    items: list[TopicCandidate] = []
    for title, url in zip(titles, urls, strict=False):
        if title and url:
            items.append(TopicCandidate(
                title=str(title), category=category, sources=[str(url)],
                signals={"search_interest_proxy": 40.0, "current_interest_proxy": 40.0},
            ))
    return items


def wikipedia_search_url(term: str, lang: str = "en", limit: int = 10) -> str:
    from urllib.parse import quote_plus

    return (f"https://{lang}.wikipedia.org/w/api.php?action=opensearch"
            f"&search={quote_plus(term)}&limit={limit}&namespace=0&format=json")

