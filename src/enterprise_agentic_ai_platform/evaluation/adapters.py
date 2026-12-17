import re
from dataclasses import dataclass
from typing import Protocol

from ..retrieval.contracts import Retriever
from .models import Document, Mode, RetrievalResult


class EvaluationRetriever(Protocol):
    def retrieve(
        self, tenant_id: str, text: str, mode: Mode, k: int
    ) -> list[RetrievalResult]: ...


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[\w-]+", text.casefold()))


@dataclass
class FixtureRetriever:
    """Label-blind lexical control shared across mode aliases."""

    documents: list[Document]

    def retrieve(
        self, tenant_id: str, text: str, mode: Mode, k: int
    ) -> list[RetrievalResult]:
        terms = tokens(text)
        matches = [
            (-len(common), d.document_id)
            for d in self.documents
            if d.tenant_id == tenant_id and (common := terms & tokens(d.text))
        ]
        return [
            RetrievalResult(tenant_id=tenant_id, document_id=d)
            for _, d in sorted(matches)[:k]
        ]


class ScopeViolation(Exception):
    def __init__(self, count: int = 1):
        self.count = count


@dataclass
class PipelineAdapter:
    pipelines: dict[Mode, Retriever]
    mapping: dict[tuple[str, str], str]

    def retrieve(
        self, tenant_id: str, text: str, mode: Mode, k: int
    ) -> list[RetrievalResult]:
        try:
            hits = self.pipelines[mode].retrieve(tenant_id, text, k)
        except ValueError as exc:
            # Week 5 rejects scope mismatches before returning hits.
            if str(exc) in {
                "Unexpected retrieval scope",
                "Tenant mismatch",
                "Unexpected candidate",
                "Unexpected retrieval payload",
            }:
                raise ScopeViolation from exc
            raise
        violations = sum(
            h.chunk.tenant_id != tenant_id
            or (tenant_id, h.chunk.document_id) not in self.mapping
            for h in hits
        )
        if violations:
            raise ScopeViolation(violations)
        ids = dict.fromkeys(self.mapping[tenant_id, h.chunk.document_id] for h in hits)
        return [RetrievalResult(tenant_id=tenant_id, document_id=d) for d in ids]
