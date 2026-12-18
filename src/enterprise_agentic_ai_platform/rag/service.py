import json

from pydantic import BaseModel

from ..core.config import Settings
from ..core.guardrails import check_output, check_query
from ..embeddings.sentence_transformer import TokenLimitExceeded
from ..retrieval.vector import Hit, Retriever
from .generation import SYSTEM, Generation, Provider


class Citation(BaseModel):
    chunk_id: str
    document_id: str
    page_number: int | None
    section: str | None
    score: float


class Answer(BaseModel):
    answer: str = "Insufficient evidence."
    citations: list[Citation] = []


class GenerationError(Exception):
    pass


def build_context(
    question: str, hits: list[Hit], settings: Settings
) -> tuple[str, dict[str, Citation]]:
    # One token per UTF-8 byte conservatively bounds byte-level BPE.
    def render(sources: list[dict[str, str]]) -> str:
        return json.dumps(
            {"question": question, "sources": sources}, ensure_ascii=False
        )

    base = len(render([]).encode())
    remaining = (
        settings.llm_context_window
        - settings.llm_max_output_tokens
        - len(SYSTEM.encode())
        - base
        - 32
    )
    if remaining < 0:
        raise TokenLimitExceeded("Question exceeds prompt budget")
    budget = min(remaining, settings.rag_max_context_tokens)
    sources: list[dict[str, str]] = []
    citations = {}
    for hit in hits:
        c = hit.chunk
        candidate = [*sources, {"id": c.chunk_id, "text": c.text}]
        if not c.text.strip() or len(render(candidate).encode()) - base > budget:
            continue
        sources = candidate
        citations[c.chunk_id] = Citation(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            page_number=c.page_number,
            section=c.section,
            score=hit.score,
        )
    return render(sources), citations


def query(
    tenant_id: str,
    question: str,
    top_k: int,
    retriever: Retriever,
    provider: Provider,
    settings: Settings,
) -> Answer:
    check_query(question, settings.max_query_length)
    hits = retriever.retrieve(tenant_id, question, top_k)
    if any(hit.chunk.tenant_id != tenant_id for hit in hits):
        raise ValueError("Tenant mismatch")
    prompt, sources = build_context(question, hits, settings)
    if not sources:
        return Answer()
    try:
        result = Generation.model_validate(provider.generate(prompt))
        check_output(result.answer)
        if not result.answer and not result.citations:
            return Answer()
        if (
            not result.answer
            or not result.citations
            or not sources.keys() >= set(result.citations)
        ):
            raise ValueError("Invalid citations")
        for key in result.citations:
            source = sources[key]
            check_output(key, source.document_id, source.section or "")
        return Answer(
            answer=result.answer,
            citations=[sources[k] for k in dict.fromkeys(result.citations)],
        )
    except Exception as error:
        raise GenerationError from error
