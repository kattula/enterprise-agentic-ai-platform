from contextlib import ExitStack, closing
from functools import lru_cache

import httpx
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException

from ...core.config import RetrievalMode, Settings
from ...core.guardrails import check_query
from ...embeddings.sentence_transformer import (
    SentenceTransformerEmbeddingProvider,
    TokenLimitExceeded,
)
from ...rag.generation import FakeProvider, OpenAIProvider
from ...rag.service import Answer, GenerationError, query
from ...retrieval.bm25 import BM25Retriever
from ...retrieval.pipeline import RetrievalDebug, RetrievalPipeline
from ...retrieval.vector import Filters, QdrantRetriever
from ..auth import TenantDependency
from ..errors import ApiError

router = APIRouter(tags=["Query"])


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=4096)
    top_k: int | None = Field(default=None, ge=1)
    filters: Filters = Filters()
    retrieval_mode: RetrievalMode | None = None
    retrieval_debug: bool = False


class QueryAnswer(Answer):
    retrieval_debug: RetrievalDebug | None = Field(
        None, exclude_if=lambda value: value is None
    )


@lru_cache(maxsize=1)
def embeddings(model: str, batch_size: int) -> SentenceTransformerEmbeddingProvider:
    return SentenceTransformerEmbeddingProvider(model, batch_size)


@router.post("/query")
def ask(
    body: QueryRequest,
    request: Request,
    response: Response,
    context: TenantDependency,
) -> QueryAnswer:
    s: Settings = request.app.state.settings
    try:
        check_query(body.question, s.max_query_length)
    except ValueError:
        raise ApiError(422, "INVALID_QUERY", "Invalid question.") from None
    k = body.top_k or s.rag_top_k
    if k > s.rag_max_top_k:
        raise ApiError(422, "INVALID_TOP_K", "Requested too many results.")
    provider = FakeProvider() if s.llm_provider == "fake" else OpenAIProvider(s)
    try:
        mode = body.retrieval_mode or s.retrieval_mode
        with ExitStack() as stack:
            dense = None
            if mode != "sparse":
                client = stack.enter_context(
                    closing(
                        QdrantClient(
                            url=s.qdrant_url,
                            timeout=s.qdrant_timeout_seconds,
                            check_compatibility=False,
                        )
                    )
                )
                dense = QdrantRetriever(
                    client, embeddings(s.embedding_model, s.embedding_batch_size), s
                )
            retriever = RetrievalPipeline(
                s,
                mode,
                dense,
                BM25Retriever(request.app.state.ingestion_pipeline.repository),
                request.app.state.reranker,
                body.filters,
            )
            answer = query(context.tenant_id, body.question, k, retriever, provider, s)
            response.headers["X-Reranker-Status"] = retriever.debug.reranker_status
            return QueryAnswer(
                answer=answer.answer,
                citations=answer.citations,
                retrieval_debug=retriever.debug if body.retrieval_debug else None,
            )
    except TokenLimitExceeded as error:
        raise ApiError(422, "TOKEN_LIMIT", "Question exceeds model limits.") from error
    except Exception as error:
        cause = error.__cause__ if isinstance(error, GenerationError) else error
        if isinstance(cause, ResponseHandlingException):
            cause = cause.source
        if isinstance(cause, (TimeoutError, httpx.TimeoutException)):
            raise ApiError(504, "UPSTREAM_TIMEOUT", "Upstream timed out.") from error
        if isinstance(error, GenerationError):
            raise ApiError(
                502, "GENERATION_FAILED", "Unable to generate a grounded answer."
            ) from error
        raise ApiError(503, "RETRIEVAL_FAILED", "Retrieval unavailable.") from error
