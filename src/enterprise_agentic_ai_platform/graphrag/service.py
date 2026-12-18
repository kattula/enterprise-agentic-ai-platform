from dataclasses import dataclass
from time import perf_counter

from ..core.guardrails import check_query
from ..core.identity import AuthenticatedTenantContext
from ..retrieval.contracts import Retriever
from .context_builder import build_context
from .entity_linker import EntityLinker
from .fusion import fuse
from .graph_retriever import GraphRetriever, validate_bounds
from .models import GraphRAGResult
from .tracing import build_trace


@dataclass
class GraphRAGService:
    entity_linker: EntityLinker
    vector_retriever: Retriever
    graph_retriever: GraphRetriever

    def query_authenticated(
        self,
        query: str,
        *,
        context: AuthenticatedTenantContext,
        top_k: int = 10,
        max_hops: int = 3,
    ) -> GraphRAGResult:
        return self.query(query, context.tenant_id, top_k, max_hops)

    def query(
        self, query: str, tenant_id: str, top_k: int = 10, max_hops: int = 3
    ) -> GraphRAGResult:
        started = perf_counter()
        validate_bounds(tenant_id, top_k, max_hops)
        check_query(query)
        linked = self.entity_linker.link(query, tenant_id)
        hits = self.vector_retriever.retrieve(tenant_id, query, top_k)
        if any(hit.chunk.tenant_id != tenant_id for hit in hits):
            raise ValueError("Unexpected vector tenant")
        graph = self.graph_retriever.retrieve(linked, tenant_id, max_hops, top_k)
        fused = fuse(hits, graph)
        context = build_context(fused, max_evidence=min(10, top_k))
        trace = build_trace(query, linked, hits, graph, fused, started)
        return GraphRAGResult(hits, graph, fused, context, trace)
