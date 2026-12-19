import pytest

from performance.cost import estimate


def test_synthetic_prices() -> None:
    costs = estimate(2, 10000, 0.5, 0.001)
    assert costs.hourly_compute == 1
    assert costs.monthly_compute == 730
    assert costs.monthly_llm == 10
    assert costs.monthly_total == 740
    assert costs.per_thousand == 74
    assert estimate(1, 1, 0, 0).monthly_total == 0


@pytest.mark.parametrize("bad", [-1, float("inf"), float("nan")])
def test_invalid_prices(bad: float) -> None:
    for args in [(1, 1, bad), (1, bad, 1), (bad, 1, 1), (0, 1, 1)]:
        with pytest.raises(ValueError):
            estimate(1, *args)
    with pytest.raises(ValueError):
        estimate(0, 1, 1, 1)
