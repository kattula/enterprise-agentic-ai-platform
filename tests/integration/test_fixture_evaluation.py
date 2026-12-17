import csv
from pathlib import Path

from pytest import MonkeyPatch, warns

from enterprise_agentic_ai_platform.evaluation.baseline import overall, read_report
from enterprise_agentic_ai_platform.evaluation.cli import main


def test_fixture_cli(tmp_path: Path) -> None:
    assert main(["validate"]) == 0
    assert main(["validate", "--dataset", str(tmp_path / "missing")]) == 2
    output = tmp_path / "reports"
    report = output / "report.json"
    baseline = tmp_path / "base.json"
    args = ["run", "--engine", "fixture", "--mode", "all", "--output", str(output)]
    assert main(args) == 0
    first = read_report(report)
    assert len(first.queries) == 104
    assert all(a.answerable == 24 and a.no_answer == 2 for a in overall(first).values())
    assert "Fixture" in (output / "report.md").read_text()
    assert "emissions" not in report.read_text()
    for filename, count in [("queries", 104), ("comparison", len(first.aggregates))]:
        with (output / f"{filename}.csv").open() as stream:
            assert len(list(csv.DictReader(stream))) == 4 * count
    assert main(["baseline", "--report", str(report), "--output", str(baseline)]) == 0
    assert main(args) == 0
    assert [q.metrics for q in first.queries] == [
        q.metrics for q in read_report(report).queries
    ]
    compare = ["compare", "--baseline", str(baseline), "--report", str(report)]
    assert main(compare) == 0
    config = tmp_path / "strict.yaml"
    config.write_text("thresholds: {min_mrr_10: 1}\n")
    assert main([*args, "--config", str(config)]) == 1
    assert main([*compare, "--config", str(config)]) == 1
    assert main(["run", "--mode", "bm25", "--output", str(output)]) == 0
    assert main(compare) == 1


def test_isolated_seed_and_pipeline(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    from enterprise_agentic_ai_platform.evaluation import live

    class Embeddings:
        dimension = 384

        def __init__(self, model: str, batch: int) -> None:
            pass

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return [[1.0] + [0.0] * 383 for _ in texts]

        def embed_query(self, text: str) -> list[float]:
            return self.embed_documents([text])[0]

    root = tmp_path / "demo"
    monkeypatch.setattr(live, "ROOT", root)
    monkeypatch.setattr(live, "SentenceTransformerEmbeddingProvider", Embeddings)
    monkeypatch.setenv("INGESTION_DATA_DIR", str(tmp_path / "production"))
    output = tmp_path / "out"
    args = ["run", "--engine", "live", "--mode", "bm25", "--output", str(output)]
    assert main(args) == 2
    with warns(UserWarning, match="Payload indexes"):
        assert main(["seed"]) == 0
    (mapping,) = root.glob("*/mapping.json")
    before = mapping.read_bytes()
    assert main(["seed"]) == 0 and mapping.read_bytes() == before
    assert not (tmp_path / "production").exists()
    assert main(args) == 0
    assert overall(read_report(output / "report.json"))["bm25"].violations == 0
    # Constant embeddings exercise dense plumbing without a model download.
    config = tmp_path / "live.yaml"
    config.write_text(
        "engine: live\nmodes: [dense, hybrid]\nthresholds: {max_error_rate: 0}\n"
    )
    assert main(["run", "--config", str(config), "--output", str(output)]) == 0
