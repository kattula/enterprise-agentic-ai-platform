from collections import defaultdict

from ..retrieval.contracts import Hit
from ..retrieval.rrf import reciprocal_rank_fusion
from .models import FusedEvidence, GraphEvidence


def fuse(
    vector: list[Hit], graph: list[GraphEvidence], k: int = 60
) -> list[FusedEvidence]:
    hits: dict[str, Hit] = {}
    paths: dict[str, list[GraphEvidence]] = defaultdict(list)
    for hit in vector:
        hits.setdefault(hit.chunk.chunk_id, hit)
    for item in graph:
        for chunk_id in item.source_chunk_ids:
            paths[chunk_id].append(item)
    ranking = reciprocal_rank_fusion([list(hits), list(paths)], k)
    return [
        FusedEvidence(key, score, hits.get(key), tuple(paths.get(key, ())))
        for key, score in ranking
    ]
