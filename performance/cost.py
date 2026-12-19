"""USD projections with caller-supplied prices."""

from dataclasses import dataclass
from math import isfinite

from performance.capacity import positive

HOURS = 730


@dataclass(frozen=True)
class Costs:
    hourly_compute: float
    monthly_compute: float
    monthly_llm: float
    monthly_total: float
    per_thousand: float


def estimate(
    replicas: int,
    monthly_requests: float,
    replica_hourly_usd: float,
    llm_cost_per_request_usd: float,
) -> Costs:
    positive(replicas, "replicas")
    positive(monthly_requests, "monthly requests")
    for price in (replica_hourly_usd, llm_cost_per_request_usd):
        if not isfinite(price) or price < 0:
            raise ValueError("USD prices must be finite and nonnegative")
    hourly = replicas * replica_hourly_usd
    compute = hourly * HOURS
    llm = monthly_requests * llm_cost_per_request_usd
    total = compute + llm
    unit = total / monthly_requests * 1000
    if not isfinite(total) or not isfinite(unit):
        raise ValueError("cost exceeds numeric range")
    return Costs(hourly, compute, llm, total, unit)
