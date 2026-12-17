from dataclasses import dataclass
from typing import Literal

from ..knowledge_graph.models import GraphPath
from ..retrieval.contracts import Hit


@dataclass(frozen=True)
class LinkedEntity:
    id: str
    name: str
    type: str
    confidence: float
    tenant_id: str


@dataclass(frozen=True)
class GraphEvidence:
    path: GraphPath
    text: str
    source_chunk_ids: tuple[str, ...]


@dataclass(frozen=True)
class FusedEvidence:
    chunk_id: str
    score: float
    vector: Hit | None
    graph: tuple[GraphEvidence, ...]

    @property
    def evidence_type(self) -> Literal["vector", "graph", "both"]:
        if self.vector is None:
            return "graph"
        return "both" if self.graph else "vector"


@dataclass(frozen=True)
class GraphRAGTrace:
    query: str
    linked_entities: list[LinkedEntity]
    vector_result_count: int
    graph_result_count: int
    fused_result_count: int
    graph_paths: list[GraphPath]
    source_chunk_ids: list[str]
    elapsed_ms: float


@dataclass(frozen=True)
class GraphRAGResult:
    vector_hits: list[Hit]
    graph_evidence: list[GraphEvidence]
    fused_evidence: list[FusedEvidence]
    context: str
    trace: GraphRAGTrace
