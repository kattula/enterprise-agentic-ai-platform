import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..evaluation.aggregator import aggregate
from ..evaluation.baseline import compare, overall
from ..evaluation.dataset import configuration, load_dataset
from ..evaluation.metrics import score
from ..evaluation.models import EvaluationReport, Mode, Rate
from .contracts import Candidate, Contract, Policy, Text, unique_mapping
from .registry import ModelEntry, ModelRegistry


class Metrics(Contract):
    recall_at_5: Rate
    mrr: Rate
    p95_latency_ms: float = Field(ge=0)


class Report(Contract):
    run_id: Text
    candidate: Candidate
    sample_count: int = Field(gt=0)
    metrics: Metrics
    source: Literal["synthetic", "week6-fixture", "week6-live"]


def adapt(report: EvaluationReport, model: ModelEntry, mode: Mode) -> Report:
    """Attach intended release context. Week 6 measures only retrieval."""
    config = configuration(Path("configs/evaluation.yaml"))
    data = load_dataset(config)
    if (
        report.dataset_version != config.dataset_version
        or report.corpus_version != config.corpus_version
        or report.dataset_hash != data.dataset_hash
        or report.corpus_hash != data.corpus_hash
        or report.document_count != len(data.documents)
        or report.dataset_size != len(data.queries)
        or not report.commit
        or not report.environment
        or not report.retrieval
        or not report.regression.passed
        or not compare(report, report.thresholds, report.live_latency_gate).passed
    ):
        raise ValueError("Incompatible or failed Week 6 evaluation")
    row = overall(report)[mode]
    rows = [q for q in report.queries if q.mode == mode]
    if len(rows) != row.count or row.failures or row.violations:
        raise ValueError("Incomplete or failed queries")
    for result, query in zip(rows, data.queries, strict=True):
        expected = (
            {k: score(result.ranked_ids, query.grades, k) for k in config.ks}
            if query.relevant_document_ids
            else {}
        )
        if (
            result.query_id != query.query_id
            or result.tenant_id != query.tenant_id
            or result.answerable != bool(query.relevant_document_ids)
            or result.metrics != expected
            or result.violations
            or result.error is not None
        ):
            raise ValueError("Invalid query evidence")
    if row != next(r for r in aggregate(rows) if r.group == "overall"):
        raise ValueError("Aggregate mismatch")
    return Report(
        source="week6-live" if report.engine == "live" else "week6-fixture",
        run_id=f"{report.commit}@{report.timestamp.isoformat()}",
        candidate=Candidate(
            model_id=model.id,
            prompt=model.prompt,
            dataset=report.dataset_version,
            mode=mode,
        ),
        sample_count=row.count,
        metrics=Metrics(
            recall_at_5=row.metrics[5]["recall"],
            mrr=row.metrics[10]["mrr"],
            p95_latency_ms=row.latency.p95_ms,
        ),
    )


def read(
    path: Path, models: ModelRegistry, model_id: str | None, mode: Mode | None
) -> Report:
    payload = json.loads(
        path.read_text(encoding="utf8"), object_pairs_hook=unique_mapping
    )
    if model_id is None and mode is None:
        report = Report.model_validate(payload)
        if report.source != "synthetic":
            raise ValueError("Only synthetic summaries are accepted")
        return report
    if not model_id or not mode:
        raise ValueError("Week 6 needs both model and mode")
    return adapt(EvaluationReport.model_validate(payload), models.get(model_id), mode)


def check(report: Report, policy: Policy, test_mode: bool) -> list[str]:
    failures = []
    if not test_mode:
        if report.source != "week6-live":
            failures.append("fixture_forbidden")
        failures.append("promotion_blocked_missing_generation_evidence")
    if report.candidate != policy.candidate:
        failures.append("candidate_mismatch")
    if report.sample_count < policy.min_samples:
        failures.append("insufficient_samples")
    if report.metrics.recall_at_5 < policy.min_recall_at_5:
        failures.append("recall_at_5_below_minimum")
    if report.metrics.mrr < policy.min_mrr:
        failures.append("mrr_below_minimum")
    if report.metrics.p95_latency_ms > policy.max_p95_latency_ms:
        failures.append("p95_latency_ms_above_maximum")
    return failures
