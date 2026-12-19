"""Explainable 0-100 scoring. Unavailable metrics are labelled proxies/estimates."""

from __future__ import annotations

from pydantic import BaseModel

from youtube_factory.common.util import normalized_title_key
from youtube_factory.discovery.models import TopicCandidate

# signal name -> (default when absent, weight). Weights sum to 1.0.
_FACTORS: dict[str, tuple[float, float]] = {
    "current_interest_proxy": (50.0, 0.15),
    "search_interest_proxy": (50.0, 0.15),
    "audience_relevance": (60.0, 0.15),
    "competition_proxy": (50.0, 0.05),  # lower competition = higher score (inverted below)
    "retention_potential": (60.0, 0.15),
    "visual_potential": (50.0, 0.10),
    "research_quality": (50.0, 0.10),
    "evergreen": (50.0, 0.05),
    "language_suitability": (70.0, 0.05),
    "production_ease": (50.0, 0.05),
}


class ScoreResult(BaseModel):
    slug: str
    score: float
    total: float
    breakdown: dict[str, float]
    explanation: list[str]


def score_candidate(candidate: TopicCandidate, min_score: float = 70) -> ScoreResult:
    breakdown: dict[str, float] = {}
    total = 0.0
    for name, (default, weight) in _FACTORS.items():
        raw = candidate.signals.get(name, default)
        value = (100.0 - raw) if name == "competition_proxy" else raw
        value = max(0.0, min(100.0, float(value)))
        breakdown[name] = round(value * weight, 2)
        total += value * weight
    score = round(total, 1)
    explanation = [
        f"score={score} (estimate; search/competition figures are proxy metrics, not measured YouTube data)",
        f"minimum_score={min_score}; eligible={score >= min_score}",
        "breakdown (weighted): " + ", ".join(f"{k}={v}" for k, v in breakdown.items()),
    ]
    return ScoreResult(slug=candidate.slug, score=score, total=score,
                       breakdown=breakdown, explanation=explanation)


def _similar(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def dedupe_candidates(candidates: list[TopicCandidate], history: list[str],
                      threshold: float = 0.8) -> list[TopicCandidate]:
    """Drop exact-slug history repeats and near-duplicate titles (Jaccard >= threshold)."""
    kept: list[TopicCandidate] = []
    kept_keys: list[frozenset[str]] = []
    history_keys = [normalized_title_key(h.replace("-", " ")) for h in history]
    for cand in candidates:
        if cand.slug in history:
            continue
        key = normalized_title_key(cand.title)
        if any(_similar(key, k) >= threshold for k in [*kept_keys, *history_keys]):
            continue
        kept.append(cand)
        kept_keys.append(key)
    return kept


def select_topic(candidates: list[TopicCandidate], history: list[str], categories: list[str],
                 min_score: float, threshold: float = 0.8) -> TopicCandidate | None:
    """Highest-scoring eligible candidate, or None (caller waits for next run)."""
    eligible = [c for c in dedupe_candidates(candidates, history, threshold)
                if not categories or c.category in categories]
    best: TopicCandidate | None = None
    best_score = -1.0
    for cand in eligible:
        result = score_candidate(cand, min_score=min_score)
        cand.score = result.score
        cand.score_explanation = result.explanation
        if result.score >= min_score and result.score > best_score:
            best, best_score = cand, result.score
    if best is not None:
        best.selection_status = "selected"
    return best
