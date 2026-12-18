from ..rag.service import Citation
from ..retrieval.contracts import Retriever
from .state import AgentInput, Evidence, validate_input

TOP_K = 3


def search_documents(request: AgentInput, retriever: Retriever) -> list[Evidence]:
    query = validate_input(request)
    tenant = request["tenant_id"]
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
        source = Citation(
            document_id=chunk.document_id,
            chunk_id=chunk.chunk_id,
            page_number=chunk.page_number,
            section=chunk.section,
            score=hit.score,
        )
        evidence.append(Evidence(text=chunk.text, source=source))
    return evidence
