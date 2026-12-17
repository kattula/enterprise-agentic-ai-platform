import platform
import subprocess
from datetime import UTC, datetime
from time import perf_counter

from .adapters import EvaluationRetriever, ScopeViolation
from .aggregator import aggregate
from .baseline import compare, read_report
from .metrics import score
from .models import (
    EvaluationConfiguration,
    EvaluationDataset,
    EvaluationQuery,
    EvaluationReport,
    Mode,
    QueryEvaluationResult,
    RegressionResult,
)


def commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run(
    data: EvaluationDataset,
    c: EvaluationConfiguration,
    retriever: EvaluationRetriever,
    identifiers: dict[str, str | float | int | bool],
) -> EvaluationReport:
    owners = {d.document_id: d.tenant_id for d in data.documents}
    limit = max(c.ks)

    def execute(q: EvaluationQuery, mode: Mode) -> QueryEvaluationResult:
        ids = []
        violations = 0
        error = None
        start = perf_counter()
        try:
            hits = retriever.retrieve(q.tenant_id, q.text, mode, limit)
            elapsed = perf_counter() - start
            violations = sum(
                h.tenant_id != q.tenant_id or owners.get(h.document_id) != q.tenant_id
                for h in hits
            )
            if violations:
                error = "scope_violation"
            else:
                ids = list(dict.fromkeys(h.document_id for h in hits))[:limit]
        except ScopeViolation as exc:
            elapsed = perf_counter() - start
            violations = exc.count
            error = "scope_violation"
        except Exception as exc:
            elapsed = perf_counter() - start
            error = type(exc).__name__
        return QueryEvaluationResult(
            mode=mode,
            query_id=q.query_id,
            category=q.category,
            difficulty=q.difficulty,
            tenant_id=q.tenant_id,
            ranked_ids=ids,
            answerable=bool(q.relevant_document_ids),
            latency_ms=1000 * elapsed,
            violations=violations,
            error=error,
            metrics={k: score(ids, q.grades, k) for k in c.ks}
            if q.relevant_document_ids
            else {},
        )

    rows: list[QueryEvaluationResult] = []
    warmup_violations = 0
    for mode in c.modes:
        for i in range(c.warmup):
            warmup_violations += execute(
                data.queries[i % len(data.queries)], mode
            ).violations
        rows.extend(execute(q, mode) for q in data.queries)
    env = "-".join(
        (
            c.environment,
            platform.system(),
            platform.machine(),
            platform.python_version(),
        )
    )
    report = EvaluationReport(
        timestamp=datetime.now(UTC),
        commit=commit(),
        dataset_version=c.dataset_version,
        corpus_version=c.corpus_version,
        dataset_hash=data.dataset_hash,
        corpus_hash=data.corpus_hash,
        dataset_size=len(data.queries),
        document_count=len(data.documents),
        engine=c.engine,
        environment=env,
        retrieval=identifiers,
        ks=sorted(c.ks),
        warmup=c.warmup,
        warmup_violations=warmup_violations,
        queries=rows,
        aggregates=aggregate(rows),
        regression=RegressionResult(),
        thresholds=c.thresholds,
        live_latency_gate=c.live_latency_gate and c.engine == "live",
    )
    report.regression = compare(
        report,
        c.thresholds,
        c.engine == "live" and c.live_latency_gate,
        read_report(c.baseline) if c.baseline else None,
    )
    return report
