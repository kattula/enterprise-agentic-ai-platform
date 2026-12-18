from typing import Protocol

from enterprise_agentic_ai_platform.observability.tracing import operation

from ..knowledge_graph.models import GraphPath
from ..retrieval.contracts import validate_request
from .models import GraphEvidence, LinkedEntity


class PathReader(Protocol):
    def evidence_paths(
        self, tenant_id: str, entity_ids: list[str], max_depth: int, limit: int
    ) -> list[GraphPath]: ...


def validate_bounds(tenant_id: str, top_k: int, max_hops: int) -> None:
    validate_request(tenant_id, top_k)
    if top_k > 100 or type(max_hops) is not int or not 1 <= max_hops <= 3:
        raise ValueError("Expected top_k 1–100 and max_hops 1–3")


class GraphRetriever:
    def __init__(self, repository: PathReader) -> None:
        self.repository = repository

    @operation("graph.retrieve")
    def retrieve(
        self,
        linked_entities: list[LinkedEntity],
        tenant_id: str,
        max_hops: int = 3,
        top_k: int = 10,
    ) -> list[GraphEvidence]:
        validate_bounds(tenant_id, top_k, max_hops)
        if any(e.tenant_id != tenant_id for e in linked_entities):
            raise ValueError("Unexpected linked tenant")
        ids = list(dict.fromkeys(e.id for e in linked_entities))[:10]
        if not ids:
            return []
        evidence = []
        for path in self.repository.evidence_paths(tenant_id, ids, max_hops, top_k)[
            :top_k
        ]:
            if any(
                f.tenant_id != tenant_id for f in [*path.nodes, *path.relationships]
            ):
                raise ValueError("Unexpected graph tenant")
            if (
                not 1 <= path.hop_count <= max_hops
                or len(path.nodes) != path.hop_count + 1
            ):
                raise ValueError("Invalid graph path")
            text = path.nodes[0].name
            sources: dict[str, None] = {}
            for i, edge in enumerate(path.relationships):
                target = path.nodes[i + 1]
                if (
                    edge.source_entity_id != path.nodes[i].id
                    or edge.target_entity_id != target.id
                ):
                    raise ValueError("Invalid relationship endpoints")
                text += f" -[{edge.type}]-> {target.name}"
                sources.update(dict.fromkeys(sorted(edge.source_chunk_ids)))
            evidence.append(GraphEvidence(path, text, tuple(sources)))
        return evidence
