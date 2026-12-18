from enterprise_agentic_ai_platform.observability.tracing import operation

from ..core.guardrails import check_output
from ..core.identity import TenantScope
from ..rag.service import Citation
from ..retrieval.contracts import Retriever
from .state import AgentInput, Evidence, validate_input

TOP_K = 3


@operation("agent.tool.execute")
def search_documents(
    request: AgentInput,
    retriever: Retriever,
    *,
    context: TenantScope,
) -> list[Evidence]:
    query = validate_input(request)
    tenant = context.tenant_id
    if tenant != request["tenant_id"]:
        raise ValueError("Unexpected tool scope")
    hits = retriever.retrieve(tenant, query, TOP_K)
    if len(hits) > TOP_K or any(hit.chunk.tenant_id != tenant for hit in hits):
        raise ValueError("Unexpected retrieval scope")
    evidence: list[Evidence] = []
    for hit in hits:
        chunk = hit.chunk
        if (
            not chunk.text.strip()
            or not chunk.document_id.strip()
            or not chunk.chunk_id.strip()
        ):
            continue
        check_output(chunk.text, chunk.section or "", chunk.chunk_id, chunk.document_id)
        source = Citation(
            document_id=chunk.document_id,
            chunk_id=chunk.chunk_id,
            page_number=chunk.page_number,
            section=chunk.section,
            score=hit.score,
        )
        evidence.append(Evidence(text=chunk.text, source=source))
    return evidence
