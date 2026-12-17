from collections import defaultdict
from statistics import fmean

from .latency import statistics
from .models import AggregateEvaluationResult, Mode, QueryEvaluationResult


def aggregate(rows: list[QueryEvaluationResult]) -> list[AggregateEvaluationResult]:
    groups: dict[tuple[Mode, str, str], list[QueryEvaluationResult]] = defaultdict(list)
    for r in rows:
        groups[r.mode, "overall", "all"].append(r)
        for field in ("category", "difficulty", "tenant_id"):
            groups[r.mode, field, getattr(r, field)].append(r)
    results = []
    for (mode, group, value), items in groups.items():
        valid = [r for r in items if r.answerable]
        failures = sum(r.error is not None for r in items)
        names = {"rr": "mrr", "hit": "hit_rate"}
        metrics = (
            {
                k: {
                    names.get(n, n): fmean(r.metrics[k][n] for r in valid)
                    for n in scores
                }
                for k, scores in valid[0].metrics.items()
            }
            if valid
            else {}
        )
        results.append(
            AggregateEvaluationResult(
                mode=mode,
                group=group,
                value=value,
                count=len(items),
                answerable=len(valid),
                no_answer=len(items) - len(valid),
                correct_abstentions=sum(
                    not r.answerable and not r.ranked_ids and not r.error for r in items
                ),
                successes=len(items) - failures,
                failures=failures,
                error_rate=failures / len(items),
                violations=sum(r.violations for r in items),
                metrics=metrics,
                latency=statistics([r.latency_ms for r in items]),
            )
        )
    return results
