from youtube_factory.discovery.sources import parse_open_deep_link_json, parse_rss
from youtube_factory.scoring.scorer import dedupe_candidates, score_candidate, select_topic

RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Why the Sky Is Blue</title><link>https://example.org/sky</link>
<description>Rayleigh scattering explained.</description></item>
<item><title>Why the Sky Is Blue!</title><link>https://example.org/sky2</link>
<description>Duplicate.</description></item>
<item><title>Ocean Tides Explained</title><link>https://example.org/tides</link>
<description>Gravity and the Moon.</description></item>
</channel></rss>"""


def test_rss_parsing_extracts_title_link_and_slug():
    items = parse_rss(RSS, source_url="https://example.org/feed", category="science")
    assert len(items) == 3
    assert items[0].slug == "why-the-sky-is-blue"
    assert items[0].sources == ["https://example.org/sky"]
    assert items[0].signals["search_interest_proxy"]  # labelled proxy metric present


def test_dedupe_by_normalized_title_similarity():
    items = parse_rss(RSS, source_url="https://example.org/feed", category="science")
    deduped = dedupe_candidates(items, history=[], threshold=0.8)
    assert [c.slug for c in deduped] == ["why-the-sky-is-blue", "ocean-tides-explained"]


def test_dedupe_drops_recent_history_topics():
    items = parse_rss(RSS, source_url="https://example.org/feed", category="science")
    deduped = dedupe_candidates(items, history=["why-the-sky-is-blue"], threshold=0.8)
    assert [c.slug for c in deduped] == ["ocean-tides-explained"]


def test_scoring_is_0_to_100_with_explanation_and_proxy_labels():
    items = parse_rss(RSS, source_url="https://example.org/feed", category="science")
    result = score_candidate(items[0], min_score=70)
    assert 0 <= result.score <= 100
    assert result.breakdown
    assert any("proxy" in line.lower() or "estimate" in line.lower() for line in result.explanation)
    assert result.total == result.score


def test_select_topic_respects_minimum_and_categories():
    items = parse_rss(RSS, source_url="https://example.org/feed", category="science")
    for c in items:
        c.signals.update({"visual_potential": 100, "evergreen": 100, "research_quality": 100,
                          "audience_relevance": 100, "production_ease": 100})
    chosen = select_topic(items, history=[], categories=["science"], min_score=70)
    assert chosen is not None
    none_chosen = select_topic(items, history=[], categories=["history"], min_score=70)
    assert none_chosen is None


def test_wikipedia_opensearch_parsing():
    payload = ["sky", ["Sky", "Blue sky"], ["Things in the sky", "A colour"], ["https://en.wikipedia.org/wiki/Sky", "https://en.wikipedia.org/wiki/Blue_sky"]]
    items = parse_open_deep_link_json(payload, category="science")
    assert len(items) == 2
    assert items[0].sources[0].endswith("/wiki/Sky")
