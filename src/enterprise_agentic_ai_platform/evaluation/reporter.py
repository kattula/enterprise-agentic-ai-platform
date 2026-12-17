import csv
from collections.abc import Sequence
from pathlib import Path

from .models import AggregateEvaluationResult, EvaluationReport, QueryEvaluationResult


def write_csv(
    path: Path,
    rows: Sequence[AggregateEvaluationResult | QueryEvaluationResult],
    ks: list[int],
    engine: str,
) -> None:
    aggregate = isinstance(rows[0], AggregateEvaluationResult)
    names = [
        "recall",
        "precision",
        "mrr" if aggregate else "rr",
        "hit_rate" if aggregate else "hit",
        "dcg",
        "ndcg",
    ]
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        for index, r in enumerate(rows):
            fields = r.model_dump(exclude={"metrics", "latency"})
            if isinstance(r, AggregateEvaluationResult):
                fields.update(r.latency.model_dump())
            if not index:
                writer.writerow(["engine", *fields, "k", *names])
            for k in ks:
                writer.writerow(
                    [
                        engine,
                        *fields.values(),
                        k,
                        *(r.metrics.get(k, {}).get(n) for n in names),
                    ]
                )


def markdown(r: EvaluationReport) -> str:
    title = (
        "Fixture control (synthetic ranking, no model)"
        if r.engine == "fixture"
        else "Live embedded retrieval"
    )
    lines = [
        f"# {title}",
        "",
        f"{r.dataset_version} includes {r.dataset_size} queries over "
        f"{r.document_count} documents in {r.corpus_version}.",
        f"Dataset SHA-256 `{r.dataset_hash}`  ",
        f"Corpus SHA-256 `{r.corpus_hash}`  ",
        f"{r.timestamp.isoformat()} · {r.commit} · {r.environment} · "
        f"{r.warmup} warm-ups per mode",
        "",
        f"Retrieval settings `{r.retrieval}`",
        "",
        f"Thresholds `{r.thresholds.model_dump(exclude_none=True)}`",
        "Timing gates enabled"
        if r.live_latency_gate and r.engine == "live"
        else "Timing gates disabled",
        "",
        "**PASS**" if r.regression.passed else "**FAIL**",
        "",
        *["- " + f for f in r.regression.failures],
        f"Warm-up scope violations = {r.warmup_violations}",
        "",
        "## Retrieval reliability",
        "",
        "|Mode|Queries|Answerable|Abstentions / unanswerable|Failures|Error rate|"
        "Violations|Mean ms|P50 ms|P95 ms|P99 ms|Sequential QPS|",
        "|---|" + "---:|" * 11,
    ]
    for a in r.aggregates:
        if a.group == "overall":
            latency = a.latency
            lines.append(
                f"|{a.mode}|{a.count}|{a.answerable}|"
                f"{a.correct_abstentions}/{a.no_answer}|"
                f"{a.failures}|{a.error_rate:.2%}|"
                f"{a.violations}|{latency.mean_ms:.4f}|"
                f"{latency.p50_ms:.4f}|{latency.p95_ms:.4f}|"
                f"{latency.p99_ms:.4f}|{latency.queries_per_second:.2f}|"
            )
    for group in ("overall", "category", "difficulty", "tenant_id"):
        lines.extend(
            [
                "",
                f"## {group.title()}",
                "",
                "|Mode|Group|Answerable|K|Recall|Precision|MRR|Hit rate|DCG|nDCG|",
                "|---|---|" + "---:|" * 8,
            ]
        )
        for a in r.aggregates:
            if a.group == group:
                for k, s in a.metrics.items():
                    values = "|".join(
                        f"{s[n]:.4f}"
                        for n in (
                            "recall",
                            "precision",
                            "mrr",
                            "hit_rate",
                            "dcg",
                            "ndcg",
                        )
                    )
                    lines.append(f"|{a.mode}|{a.value}|{a.answerable}|{k}|{values}|")
    errors = [
        f"- {q.mode} {q.query_id} {q.error} ({q.violations} violations)"
        for q in r.queries
        if q.error
    ]
    return "\n".join([*lines, "", "## Failed queries", "", *(errors or ["None"]), ""])


def write_report(r: EvaluationReport, path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "report.json").write_text(
        r.model_dump_json(indent=2) + "\n", encoding="utf8"
    )
    (path / "report.md").write_text(markdown(r), encoding="utf8")
    write_csv(path / "queries.csv", r.queries, r.ks, r.engine)
    write_csv(path / "comparison.csv", r.aggregates, r.ks, r.engine)
