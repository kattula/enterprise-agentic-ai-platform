from collections.abc import Sequence
from math import ceil, floor
from statistics import fmean

from .models import LatencyStatistics


def percentile(samples: Sequence[float], p: float) -> float:
    if not samples or not 0 <= p <= 100:
        raise ValueError("Invalid percentile or samples")
    ordered = sorted(samples)
    x = (len(ordered) - 1) * p / 100
    low = floor(x)
    return ordered[low] + (ordered[ceil(x)] - ordered[low]) * (x - low)


def statistics(samples: list[float]) -> LatencyStatistics:
    mean = fmean(samples)
    return LatencyStatistics(
        mean_ms=mean,
        min_ms=min(samples),
        max_ms=max(samples),
        p50_ms=percentile(samples, 50),
        p95_ms=percentile(samples, 95),
        p99_ms=percentile(samples, 99),
        queries_per_second=1000 / mean if mean else 0.0,
    )
