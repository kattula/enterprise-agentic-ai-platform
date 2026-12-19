"""All CSV measurements and prices in this module are synthetic."""

from pathlib import Path

import pytest

from performance.report import read_stats, summary

HEADER = (
    "Type,Name,Request Count,Failure Count,Requests/s,Average Response Time,"
    "50%,95%,99%,Max Response Time\n"
)
DATA = (
    HEADER + "GET,/health/live,80,2,8,6,5,9,14,20\n"
    "POST,/api/v1/query,20,1,2,8,6,12,18,22\n"
    ",Aggregated,100,3,10,6.4,5,10,15,22\n"
)


def test_metrics(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.csv"
    path.write_text(DATA)
    rows = read_stats(path)
    total = rows[0]
    assert (total.p50, total.p95, total.p99) == (5, 10, 15)
    assert total.success == 97
    assert total.failure_percent == 3
    assert rows[1].failure_percent == 2.5
    assert rows[2].rps == 2
    assert "POST /api/v1/query" in summary(rows)
    assert "Planning" not in summary(rows)
    with pytest.raises(ValueError):
        summary(rows, 10, 0.8)


def test_planning(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.csv"
    path.write_text(
        HEADER + "GET,/health/live,2,0,5,1,1,1,1,1\n,Aggregated,2,0,5,1,1,1,1,1\n"
    )
    rows = read_stats(path)
    report = summary(rows, 8, 0.8, 1, 0)
    assert "replicas **2**" in report
    assert "Monthly total 1460" in report
    with pytest.raises(ValueError):
        summary(rows, 8, 0.8, 1)


@pytest.mark.parametrize(
    "data",
    [
        "",
        HEADER,
        DATA.replace("99%", "other"),
        DATA.replace("100,3", "0,0"),
        DATA.replace("100,3", "99,3"),
        DATA.replace("100,3", "100,101"),
        DATA.replace("10,6.4", "0,6.4"),
        DATA.replace("6.4", "nan"),
        DATA.replace(",15,", ",,"),
        DATA.replace(",15,", ",N/A,"),
        DATA.replace(",15,", ",-1,"),
        DATA.split(",Aggregated")[0],
    ],
)
def test_invalid_csv(tmp_path: Path, data: str) -> None:
    path = tmp_path / "synthetic.csv"
    path.write_text(data)
    with pytest.raises(ValueError):
        read_stats(path)
