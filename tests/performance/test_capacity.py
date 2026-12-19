import pytest

from performance.capacity import Capacity


def test_utilization_and_rounding() -> None:
    plan = Capacity(101, 50, 0.8)
    assert plan.effective_rps == 40
    assert plan.replicas == 3
    assert plan.capacity_at(2) == 80
    assert plan.headroom_rps == 19
    assert Capacity(100, 50, 1).replicas == 2


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_invalid_capacity(bad: float) -> None:
    for args in [(bad, 1, 1), (1, bad, 1), (1, 1, bad), (1, 1, 1.1)]:
        with pytest.raises(ValueError):
            Capacity(*args)


def test_zero_replicas() -> None:
    with pytest.raises(ValueError):
        Capacity(1, 1, 1).capacity_at(0)
