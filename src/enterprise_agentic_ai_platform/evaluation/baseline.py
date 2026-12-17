from pathlib import Path

from .models import (
    AggregateEvaluationResult,
    EvaluationReport,
    Mode,
    RegressionResult,
    RegressionThreshold,
)


def read_report(path: Path) -> EvaluationReport:
    return EvaluationReport.model_validate_json(path.read_bytes())


def overall(report: EvaluationReport) -> dict[Mode, AggregateEvaluationResult]:
    rows = {r.mode: r for r in report.aggregates if r.group == "overall"}
    if len(rows) != sum(r.group == "overall" for r in report.aggregates):
        raise ValueError("Duplicate overall mode")
    if not rows or any(
        r.count != report.dataset_size
        or r.count != r.answerable + r.no_answer
        or r.count != r.successes + r.failures
        or (r.answerable and set(r.metrics) != set(report.ks))
        for r in rows.values()
    ):
        raise ValueError("Incomplete report")
    return rows


def snapshot(report: EvaluationReport, path: Path) -> None:
    overall(report)
    if (
        not report.regression.passed
        or not compare(
            report,
            report.thresholds,
            report.engine == "live" and report.live_latency_gate,
        ).passed
    ):
        raise ValueError("Cannot promote failed evaluation")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        report.model_copy(update={"queries": []}).model_dump_json(indent=2) + "\n"
    )


def compare(
    report: EvaluationReport,
    t: RegressionThreshold,
    latency: bool = False,
    baseline: EvaluationReport | None = None,
) -> RegressionResult:
    current = overall(report)
    previous = overall(baseline) if baseline else {}
    issues = []
    if baseline:
        fields = (
            "dataset_version",
            "corpus_version",
            "dataset_hash",
            "corpus_hash",
            "engine",
            "retrieval",
            "ks",
            "environment",
            "warmup",
            "dataset_size",
            "document_count",
        )
        mismatches = [
            key for key in fields if getattr(report, key) != getattr(baseline, key)
        ]
        if previous.keys() != current.keys():
            mismatches.append("modes")
        if mismatches:
            return RegressionResult(failures=["Incompatible " + ", ".join(mismatches)])
    if report.warmup_violations:
        issues.append("Warm-up isolation violation")
    for mode, row in current.items():

        def check(failed: bool, reason: str, alias: Mode = mode) -> None:
            if failed:
                issues.append(f"{alias} {reason}")

        check(row.violations > 0, "isolation violation")
        check(
            t.max_error_rate is not None and row.error_rate > t.max_error_rate,
            "error rate",
        )
        for k, name, minimum in t.floors():
            check(
                row.metrics.get(k, {}).get(name, -1) < minimum,
                f"{name}@{k} below minimum",
            )
        if latency and t.max_p95_ms is not None:
            check(row.latency.p95_ms > t.max_p95_ms, "P95 above limit")
        if mode in previous:
            old = previous[mode]
            if t.max_quality_drop is not None:
                for k, metrics in old.metrics.items():
                    for name, value in metrics.items():
                        if name != "dcg":
                            check(
                                row.metrics.get(k, {}).get(name, -1)
                                < value - t.max_quality_drop,
                                f"{name}@{k} regression",
                            )
            if latency and t.max_latency_increase is not None:
                check(
                    row.latency.p95_ms
                    > old.latency.p95_ms * (1 + t.max_latency_increase),
                    "P95 regression",
                )
    return RegressionResult(failures=issues)
