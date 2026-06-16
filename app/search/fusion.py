"""Reciprocal Rank Fusion — merge 4 ranked result lists into one."""

from typing import Optional, List, Dict
from app.models.api import MemoryResult


def reciprocal_rank_fusion(
    result_lists: List[List[MemoryResult]],
    k: int = 60,
    mode_weights: Optional[Dict[str, float]] = None,
) -> List[MemoryResult]:
    """
    RRF score for document d = Σ weight_i / (k + rank_i(d))
    Deduplicates by memory ID. Aggregates matched_by across sources.
    """
    weights: Dict[str, float] = mode_weights or {
        "vector": 1.1,
        "lexical": 1.0,
        "graph": 0.9,
        "temporal": 0.8,
    }

    scores: Dict[str, float] = {}
    best: Dict[str, MemoryResult] = {}
    modes: Dict[str, List[str]] = {}

    for result_list in result_lists:
        for rank, result in enumerate(result_list):
            mem_id = result.id
            mode_w = max((weights.get(m, 1.0) for m in result.matched_by), default=1.0)
            scores[mem_id] = scores.get(mem_id, 0.0) + mode_w / (k + rank + 1)

            if mem_id not in best or result.score > best[mem_id].score:
                best[mem_id] = result

            existing = modes.setdefault(mem_id, [])
            for m in result.matched_by:
                if m not in existing:
                    existing.append(m)

    fused = []
    for mem_id, result in best.items():
        r = result.model_copy()
        r.score = round(scores[mem_id], 6)
        r.matched_by = modes[mem_id]
        fused.append(r)

    fused.sort(key=lambda r: r.score, reverse=True)
    return fused
