from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from ..core.config import RetrievalMode

type ID = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")]
type Tenant = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
type Mode = Literal["dense", "bm25", "hybrid", "hybrid_rerank"]
type Engine = Literal["fixture", "live"]
type Rate = Annotated[float, Field(ge=0, le=1, strict=True)]
type Scores = dict[int, dict[str, float]]
MODES: dict[Mode, RetrievalMode] = {
    "dense": "dense",
    "bm25": "sparse",
    "hybrid": "hybrid",
    "hybrid_rerank": "hybrid_rerank",
}


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )


def unique(ids: list[str]) -> None:
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate identifier")


class RelevanceJudgment(Model):
    document_id: ID
    grade: StrictInt = Field(ge=0, le=3)


class Document(Model):
    document_id: ID
    tenant_id: Tenant
    text: str = Field(min_length=1)


class EvaluationQuery(Model):
    query_id: ID
    tenant_id: Tenant
    text: str = Field(min_length=1)
    relevant_document_ids: list[ID]
    judgments: list[RelevanceJudgment] = []
    category: ID
    difficulty: Literal["easy", "medium", "hard"]
    reference_answer: str | None = None
    metadata: dict[str, object] = {}

    @model_validator(mode="after")
    def validate_labels(self) -> Self:
        unique(self.relevant_document_ids)
        unique([j.document_id for j in self.judgments])
        for j in self.judgments:
            if (j.grade > 0) != (j.document_id in self.relevant_document_ids):
                raise ValueError("Inconsistent grade")
        return self

    @property
    def grades(self) -> dict[str, int]:
        return dict.fromkeys(self.relevant_document_ids, 1) | {
            j.document_id: j.grade for j in self.judgments
        }


class EvaluationDataset(Model):
    queries: list[EvaluationQuery] = Field(min_length=1)
    documents: list[Document] = Field(min_length=1)
    dataset_hash: str
    corpus_hash: str

    @model_validator(mode="after")
    def integrity(self) -> Self:
        unique([q.query_id for q in self.queries])
        unique([d.document_id for d in self.documents])
        owners = {d.document_id: d.tenant_id for d in self.documents}
        for q in self.queries:
            if q.tenant_id not in owners.values() or any(
                owners.get(d) != q.tenant_id for d in q.grades
            ):
                raise ValueError(f"Unknown or foreign label for {q.query_id}")
        return self


class RetrievalResult(Model):
    document_id: ID
    tenant_id: Tenant


class LatencyStatistics(Model):
    mean_ms: float
    min_ms: float
    max_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    queries_per_second: float


class QueryEvaluationResult(Model):
    query_id: ID
    mode: Mode
    category: ID
    difficulty: ID
    tenant_id: Tenant
    answerable: bool
    ranked_ids: list[ID]
    latency_ms: float = Field(ge=0)
    metrics: Scores
    error: str | None = None
    violations: int = 0


class AggregateEvaluationResult(Model):
    mode: Mode
    group: str
    value: str
    count: int
    answerable: int
    no_answer: int
    correct_abstentions: int
    successes: int
    failures: int
    error_rate: Rate
    violations: int
    latency: LatencyStatistics
    metrics: Scores


class RegressionThreshold(Model):
    min_recall_5: Rate | None = None
    min_mrr_10: Rate | None = None
    min_ndcg_10: Rate | None = None
    max_error_rate: Rate | None = None
    max_p95_ms: float | None = Field(None, ge=0, strict=True)
    max_quality_drop: float | None = Field(None, ge=0, strict=True)
    max_latency_increase: float | None = Field(None, ge=0, strict=True)

    def floors(self) -> list[tuple[int, str, float]]:
        return [
            (k, name, v)
            for k, name, v in [
                (5, "recall", self.min_recall_5),
                (10, "mrr", self.min_mrr_10),
                (10, "ndcg", self.min_ndcg_10),
            ]
            if v is not None
        ]


class EvaluationConfiguration(Model):
    dataset: Path = Path("datasets/evaluation/golden_v1.jsonl")
    corpus: Path = Path("datasets/evaluation/documents.jsonl")
    dataset_version: ID = "golden_v1"
    corpus_version: ID = "demo_v1"
    modes: list[Mode] = Field(default=list(MODES), min_length=1)
    ks: list[Annotated[StrictInt, Field(gt=0)]] = Field(
        default=[1, 3, 5, 10], min_length=1
    )
    warmup: StrictInt = Field(0, ge=0)
    engine: Engine = "fixture"
    output: Path = Path("benchmarks/reports")
    environment: ID = "local"
    live_latency_gate: bool = Field(False, strict=True)
    baseline: Path | None = None
    thresholds: RegressionThreshold = RegressionThreshold()

    @model_validator(mode="after")
    def validate_options(self) -> Self:
        if len(set(self.modes)) != len(self.modes) or len(set(self.ks)) != len(self.ks):
            raise ValueError("Duplicate mode or K")
        if any(k not in self.ks for k, _, _ in self.thresholds.floors()):
            raise ValueError("Missing K for quality gate")
        return self


class RegressionResult(Model):
    failures: list[str] = []

    passed: bool = True

    @model_validator(mode="after")
    def derive_status(self) -> Self:
        self.passed = not self.failures
        return self


class EvaluationReport(Model):
    timestamp: datetime
    commit: str
    dataset_version: ID
    corpus_version: ID
    dataset_hash: str
    corpus_hash: str
    dataset_size: int
    document_count: int
    engine: Engine
    environment: str
    retrieval: dict[str, str | int | float | bool]
    ks: list[int]
    warmup: int
    warmup_violations: int
    queries: list[QueryEvaluationResult]
    aggregates: list[AggregateEvaluationResult]
    regression: RegressionResult
    thresholds: RegressionThreshold
    live_latency_gate: bool
