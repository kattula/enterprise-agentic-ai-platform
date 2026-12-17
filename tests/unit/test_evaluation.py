from math import log2
from pathlib import Path

import pytest

from enterprise_agentic_ai_platform.evaluation import runner
from enterprise_agentic_ai_platform.evaluation.adapters import (
    FixtureRetriever,
    PipelineAdapter,
    ScopeViolation,
)
from enterprise_agentic_ai_platform.evaluation.baseline import (
    compare,
    overall,
    snapshot,
)
from enterprise_agentic_ai_platform.evaluation.dataset import load_dataset
from enterprise_agentic_ai_platform.evaluation.latency import percentile, statistics
from enterprise_agentic_ai_platform.evaluation.metrics import score
from enterprise_agentic_ai_platform.evaluation.models import (
    EvaluationConfiguration as Config,
)
from enterprise_agentic_ai_platform.evaluation.models import (
    EvaluationDataset,
    EvaluationQuery,
    Mode,
    RegressionThreshold,
    RetrievalResult,
)
from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.retrieval.contracts import Hit


@pytest.fixture
def data() -> EvaluationDataset:
    return load_dataset(Config())


@pytest.mark.parametrize(
    "options",
    [
        {"ks": []},
        {"ks": [True]},
        {"ks": [1, 1]},
        {"ks": [-1]},
        {"modes": ["sparse"]},
        {"modes": ["dense", "dense"]},
        {"warmup": -1},
        {"thresholds": {"max_error_rate": 2}},
        {"ks": [1], "thresholds": {"min_recall_5": 0.5}},
    ],
)
def test_config(options: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Config.model_validate(options)


@pytest.mark.parametrize(
    "fields",
    [
        {"text": " "},
        {"tenant_id": "../"},
        {"relevant_document_ids": ["carbon", "carbon"]},
        {"judgments": [{"document_id": "carbon", "grade": 4}]},
        {"judgments": [{"document_id": "carbon", "grade": 0}]},
    ],
)
def test_query(data: EvaluationDataset, fields: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        EvaluationQuery.model_validate(data.queries[0].model_dump() | fields)


def test_integrity(tmp_path: Path, data: EvaluationDataset) -> None:
    assert len(data.queries) == 26 and len(data.documents) == 16
    assert data.queries[2].grades == {"carbon": 3, "power": 2}
    path = tmp_path / "dataset"
    q = data.queries[0]
    for content in [
        "",
        "invalid",
        q.model_dump_json() + "\n" + q.model_dump_json(),
        q.model_dump_json().replace("carbon", "missing"),
        q.model_dump_json().replace("carbon", "cash"),
    ]:
        path.write_text(content)
        with pytest.raises(ValueError):
            load_dataset(Config(dataset=path))
    path.write_text((data.documents[0].model_dump_json() + "\n") * 2)
    with pytest.raises(ValueError):
        load_dataset(Config(corpus=path))


def test_hand_calculation() -> None:
    labels = {"a": 3, "b": 1}
    ids = ["x", "x", "b", "b", "a"]
    assert score(ids, labels, 1) == dict.fromkeys(
        ["recall", "precision", "rr", "hit", "dcg", "ndcg"], 0
    )
    at_two = score(ids, labels, 2)
    assert at_two["recall"] == at_two["precision"] == at_two["rr"] == 0.5
    assert at_two["hit"] == 1
    result = score(ids, labels, 5)
    gain = 1 / log2(3) + 7 / 2
    assert result == pytest.approx(
        dict(
            recall=1,
            precision=0.4,
            rr=0.5,
            hit=1,
            dcg=gain,
            ndcg=gain / (7 + 1 / log2(3)),
        )
    )
    assert not any(score([], labels, 3).values())
    assert not any(score(ids, {}, 3).values())
    for k in [0, -1, False]:
        with pytest.raises(ValueError):
            score([], {}, k)


def test_latency() -> None:
    stats = statistics([30, 0, 20, 10])
    assert stats.mean_ms == stats.p50_ms == 15
    assert stats.min_ms == 0 and stats.max_ms == 30
    assert stats.p95_ms == pytest.approx(28.5)
    assert stats.p99_ms == pytest.approx(29.7)
    assert stats.queries_per_second == pytest.approx(1000 / 15)
    assert percentile([4], 95) == 4
    with pytest.raises(ValueError):
        percentile([], 50)


def test_pipeline_mapping() -> None:
    class Pipeline:
        tenant = "green"

        def retrieve(self, tenant_id: str, question: str, top_k: int) -> list[Hit]:
            assert tenant_id == "green" and top_k == 3
            if not question:
                raise ValueError("Unexpected candidate")
            return [
                Hit(
                    ChunkRecord(
                        str(i),
                        d,
                        self.tenant,
                        i,
                        "",
                        None,
                        None,
                        0,
                        0,
                        1,
                        "fixed",
                        "v1",
                    ),
                    1.0,
                )
                for i, d in enumerate(["a", "a", "b"])
            ]

    pipeline = Pipeline()
    adapter = PipelineAdapter(
        {"dense": pipeline}, {("green", "a"): "key", ("green", "b"): "loan"}
    )
    assert [r.document_id for r in adapter.retrieve("green", "hello", "dense", 3)] == [
        "key",
        "loan",
    ]
    with pytest.raises(ScopeViolation):
        adapter.retrieve("green", "", "dense", 3)
    pipeline.tenant = "blue"
    with pytest.raises(ScopeViolation):
        adapter.retrieve("green", "hello", "dense", 3)


def test_failure_and_aggregation(
    monkeypatch: pytest.MonkeyPatch, data: EvaluationDataset
) -> None:
    ticks = iter([0, 10, 11, 11.001, 12, 12.003, 13, 13.002])
    monkeypatch.setattr(runner, "perf_counter", lambda: next(ticks))

    class Partial:
        def retrieve(
            self, tenant_id: str, text: str, mode: Mode, k: int
        ) -> list[RetrievalResult]:
            assert mode == "bm25" and k == 3 and tenant_id == "green"
            if "Scope" in text:
                raise TimeoutError("secret")
            if "renewable" in text:
                return [
                    RetrievalResult(tenant_id=tenant_id, document_id=d)
                    for d in ["water", "power"]
                ]
            return []

    data.queries = [*data.queries[:2], data.queries[-2]]
    report = runner.run(
        data, Config(modes=["bm25"], ks=[1, 3], warmup=1), Partial(), {}
    )
    row = overall(report)["bm25"]
    assert row.latency.mean_ms == pytest.approx(2)
    assert row.answerable == 2 and row.count == 3 and row.failures == 1
    assert row.correct_abstentions == row.no_answer == 1
    assert row.error_rate == pytest.approx(1 / 3)
    assert row.metrics[3]["mrr"] == 0.25 and row.metrics[3]["hit_rate"] == 0.5
    assert row.metrics[3]["recall"] == 0.5
    assert "secret" not in report.model_dump_json()
    assert not compare(report, RegressionThreshold(max_error_rate=0)).passed
    assert {a.group for a in report.aggregates} == {
        "overall",
        "category",
        "tenant_id",
        "difficulty",
    }


def test_scope(data: EvaluationDataset, tmp_path: Path) -> None:
    class Foreign:
        def retrieve(
            self, tenant_id: str, text: str, mode: Mode, k: int
        ) -> list[RetrievalResult]:
            if mode == "bm25":
                raise ScopeViolation()
            return [
                RetrievalResult(tenant_id=tenant_id, document_id="cash"),
                RetrievalResult(tenant_id="blue", document_id="key"),
            ]

    data.queries = data.queries[:1]
    report = runner.run(data, Config(modes=["dense", "bm25"], warmup=1), Foreign(), {})
    assert not report.regression.passed and report.warmup_violations == 3
    assert overall(report)["dense"].violations == 2
    assert all(not q.ranked_ids for q in report.queries)
    with pytest.raises(ValueError):
        snapshot(report, tmp_path / "bad")


def test_gates(data: EvaluationDataset) -> None:
    original = runner.run(
        data, Config(modes=["hybrid"]), FixtureRetriever(data.documents), {}
    )
    report = original.model_copy(deep=True)
    row = overall(report)["hybrid"]
    row.latency.p95_ms = original.aggregates[0].latency.p95_ms * 2 + 1
    t = RegressionThreshold(
        max_latency_increase=0.2, max_p95_ms=0, max_quality_drop=0.05
    )
    assert compare(report, t, False, original).passed
    assert len(compare(report, t, True, original).failures) == 2
    row.metrics[5]["recall"] -= 0.1
    assert not compare(report, t, False, original).passed
    for key in (
        "dataset_hash",
        "dataset_version",
        "corpus_hash",
        "corpus_version",
        "environment",
        "engine",
        "retrieval",
        "warmup",
    ):
        changed = original.model_copy(update={key: "different"})
        assert key in compare(changed, t, True, original).failures[0]
    row.mode = "dense"
    assert "modes" in compare(report, t, True, original).failures[0]
