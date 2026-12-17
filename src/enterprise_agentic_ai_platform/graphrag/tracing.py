from time import perf_counter

from ..retrieval.contracts import Hit
from .models import FusedEvidence, GraphEvidence, GraphRAGTrace, LinkedEntity


def build_trace(
    query: str,
    linked: list[LinkedEntity],
    hits: list[Hit],
    graph: list[GraphEvidence],
    fused: list[FusedEvidence],
    started: float,
) -> GraphRAGTrace:
    return GraphRAGTrace(
        query,
        linked,
        len(hits),
        len(graph),
        len(fused),
        [g.path for g in graph],
        [item.chunk_id for item in fused],
        (perf_counter() - started) * 1000,
    )
