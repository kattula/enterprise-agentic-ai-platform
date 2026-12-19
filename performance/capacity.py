"""Illustrative linear scaling of one instance."""

from dataclasses import dataclass
from math import ceil, isfinite


def positive(value: float, name: str) -> float:
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


@dataclass(frozen=True)
class Capacity:
    peak_rps: float
    sustainable_rps: float
    utilization: float

    def __post_init__(self) -> None:
        positive(self.peak_rps, "peak RPS")
        positive(self.sustainable_rps, "sustainable RPS")
        if not 0 < self.utilization <= 1:
            raise ValueError("utilization must be in (0, 1]")
        positive(self.effective_rps, "effective RPS")

    @property
    def effective_rps(self) -> float:
        return self.sustainable_rps * self.utilization

    @property
    def replicas(self) -> int:
        return ceil(positive(self.peak_rps / self.effective_rps, "replica ratio"))

    def capacity_at(self, replicas: int) -> float:
        return positive(positive(replicas, "replicas") * self.effective_rps, "capacity")

    @property
    def headroom_rps(self) -> float:
        return self.capacity_at(self.replicas) - self.peak_rps
