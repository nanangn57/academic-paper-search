"""Reciprocal Rank Fusion."""

from __future__ import annotations


def rrf_score(ranks: list[int], k: int = 60) -> float:
    return float(sum(1.0 / (k + rank) for rank in ranks))


def fuse_rankings(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
