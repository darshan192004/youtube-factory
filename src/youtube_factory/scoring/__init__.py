"""Topic scoring, deduplication, selection."""

from youtube_factory.scoring.scorer import ScoreResult, score_candidate, select_topic

__all__ = ["ScoreResult", "score_candidate", "select_topic"]
