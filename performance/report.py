"""Read Locust's final stats snapshot, never the history series."""

import argparse
import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path

from performance.capacity import Capacity
from performance.cost import HOURS, estimate

NUMBERS = (
    "Requests/s",
    "Average Response Time",
    "50%",
    "95%",
    "99%",
    "Max Response Time",
)
REQUIRED = {"Type", "Name", "Request Count", "Failure Count", *NUMBERS}


@dataclass(frozen=True)
class Metrics:
    name: str
    requests: int
    failures: int
    rps: float
    average: float
    p50: float
    p95: float
    p99: float
    maximum: float

    @property
    def success(self) -> int:
        return self.requests - self.failures

    @property
    def failure_percent(self) -> float:
        return self.failures / self.requests * 100


def parse_row(row: dict[str, str]) -> Metrics:
    method, name = row["Type"], row["Name"]
    if name == "Aggregated" and not method:
        label = name
    elif method in {"GET", "POST"} and re.fullmatch(r"/[a-zA-Z0-9_./-]*", name):
        label = f"{method} {name}"
    else:
        raise ValueError("invalid endpoint label")
    count, failed = int(row["Request Count"]), int(row["Failure Count"])
    if count <= 0 or not 0 <= failed <= count:
        raise ValueError("zero requests or invalid request/failure counts")
    values = [float(row[key]) for key in NUMBERS]
    if not all(math.isfinite(n) and n >= 0 for n in values) or values[0] == 0:
        raise ValueError("expected positive RPS and finite nonnegative latency")
    rps, avg, p50, p95, p99, maximum = values
    # Locust buckets percentiles, so p99 may slightly exceed the raw maximum.
    if not p50 <= p95 <= p99 or avg > maximum + 1e-8:
        raise ValueError("inconsistent latency statistics")
    return Metrics(label, count, failed, rps, avg, p50, p95, p99, maximum)


def read_stats(path: Path) -> list[Metrics]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        missing = REQUIRED.difference(fields)
        if missing or len(fields) != len(set(fields)):
            raise ValueError(f"Duplicate or missing CSV columns {sorted(missing)}")
        rows: dict[str, Metrics] = {}
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise ValueError("incomplete CSV row")
                item = parse_row(row)
                if item.name in rows:
                    raise ValueError("duplicate statistics row")
                rows[item.name] = item
            except (ValueError, TypeError) as error:
                raise ValueError(
                    f"Invalid stats line {reader.line_num}. {error}"
                ) from None
    total = rows.pop("Aggregated", None)
    if not total or not rows:
        raise ValueError("Need aggregate and endpoint data")
    if (
        sum(m.requests for m in rows.values()) != total.requests
        or sum(m.failures for m in rows.values()) != total.failures
    ):
        raise ValueError("Aggregate counts disagree with endpoints")
    return [total, *rows.values()]


def summary(
    metrics: list[Metrics],
    peak_rps: float | None = None,
    utilization: float | None = None,
    replica_hourly_usd: float | None = None,
    llm_cost_per_request_usd: float | None = None,
) -> str:
    lines = [
        "# Local Locust measurements",
        "",
        "Latency in milliseconds, including failures.",
        "",
        "| Endpoint | Total | Successful | Failed | Failure % | RPS | "
        "Average | p50 | p95 | p99 | Max |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in metrics:
        lines.append(
            f"| {m.name} | {m.requests} | {m.success} | {m.failures} | "
            f"{m.failure_percent:.6g} | {m.rps:.6g} | {m.average:.6g} | "
            f"{m.p50:g} | {m.p95:g} | {m.p99:g} | {m.maximum:.6g} |"
        )
    if any(
        v is not None
        for v in (peak_rps, utilization, replica_hourly_usd, llm_cost_per_request_usd)
    ):
        if peak_rps is None or utilization is None:
            raise ValueError("Supply both peak RPS and utilization for planning")
        total = metrics[0]
        if total.failures:
            raise ValueError(
                "Planning requires a failure-free run. Omit planning flags."
            )
        plan = Capacity(peak_rps, total.rps, utilization)
        lines.extend(
            [
                "",
                "## Planning assumptions",
                "",
                f"Peak {peak_rps:g} RPS, target utilization {utilization:.2%}.",
                f"Assume one instance sustains {total.rps:.6g} RPS.",
                "Linear scaling is illustrative. Cloud capacity remains unvalidated.",
                "",
                "## Illustrative capacity",
                "",
                f"Required replicas **{plan.replicas}**, effective headroom "
                f"{plan.headroom_rps:.6g} RPS.",
                "",
            ]
        )
        for n in sorted({1, plan.replicas, plan.replicas + 1}):
            lines.append(
                f"- {n} replica(s) support {plan.capacity_at(n):.6g} effective RPS"
            )
        if replica_hourly_usd is not None or llm_cost_per_request_usd is not None:
            if replica_hourly_usd is None or llm_cost_per_request_usd is None:
                raise ValueError("Supply both USD prices")
            volume = peak_rps * 3600 * HOURS
            costs = estimate(
                plan.replicas, volume, replica_hourly_usd, llm_cost_per_request_usd
            )
            lines.extend(
                [
                    "",
                    "## Assumed USD pricing and demand",
                    "",
                    f"{replica_hourly_usd} per replica-hour, "
                    f"{llm_cost_per_request_usd} LLM per request.",
                    f"Continuous peak for {HOURS} hours gives {volume:,.6g} requests.",
                    "",
                    "## Projected costs in USD",
                    "",
                    f"- Hourly compute {costs.hourly_compute:.8g}",
                    f"- Monthly compute {costs.monthly_compute:.8g}",
                    f"- Monthly LLM {costs.monthly_llm:.8g}",
                    f"- Monthly total {costs.monthly_total:.8g}",
                    f"- Per 1,000 requests {costs.per_thousand:.8g}",
                    "- Excludes vector DB, storage, network, monitoring and extras.",
                ]
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    for option in (
        "peak-rps",
        "utilization",
        "replica-hourly-usd",
        "llm-cost-per-request-usd",
    ):
        parser.add_argument("--" + option, type=float)
    args = parser.parse_args()
    try:
        if args.csv.resolve() == args.output.resolve():
            raise ValueError("Output must differ from CSV")
        content = summary(
            read_stats(args.csv),
            args.peak_rps,
            args.utilization,
            args.replica_hourly_usd,
            args.llm_cost_per_request_usd,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    except (OSError, csv.Error, ValueError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
