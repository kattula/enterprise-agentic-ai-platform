import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import Mock, patch

import pytest

from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.retrieval.contracts import Hit
from enterprise_agentic_ai_platform.retrieval.reranker import (
    CrossEncoderReranker,
    RerankedRetriever,
    RerankingError,
)

IMPORT = "enterprise_agentic_ai_platform.retrieval.reranker.import_module"


def hit(i: int, text: str = "example") -> Hit:
    chunk = ChunkRecord(
        str(i), "d", "a", i, text, 1, None, 0, 0, len(text), "fixed", "1"
    )
    return Hit(chunk, 1 / (60 + i), i, dense_rank=i, bm25_rank=i + 1)


def test_lazy_shared_scoring() -> None:
    with patch(IMPORT) as load:
        encoder = load.return_value.CrossEncoder
        predict = encoder.return_value.predict
        predict.return_value = list(range(-20, 0))
        model = CrossEncoderReranker(Settings(_env_file=None))
        candidates = [hit(i, str(i)) for i in range(1, 23)]
        assert model.rerank("a", "q", []) == []
        load.assert_not_called()
        with ThreadPoolExecutor(4) as pool:
            results = list(
                pool.map(lambda _: model.rerank("a", "q", candidates), range(8))
            )
        encoder.assert_called_once_with(
            "BAAI/bge-reranker-base", device="cpu", max_length=512
        )
        assert predict.call_count == 8
        assert predict.call_args.args[0] == [("q", str(i)) for i in range(1, 21)]
        assert predict.call_args.kwargs["batch_size"] == 8
        for hits in results:
            assert [h.score for h in hits] == [-1, -2, -3, -4, -5]
            assert hits[0] == replace(
                candidates[19], rank=1, score=-1, rrf_rank=20, rrf_score=1 / 80
            )


def test_validation() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, reranker_batch_size=0)
    with pytest.raises(ValueError):
        Settings(_env_file=None, reranker_max_length=0)
    with pytest.raises(ValueError):
        Settings(_env_file=None, reranker_max_candidates=-1)
    model = CrossEncoderReranker(Settings(_env_file=None))
    with patch(IMPORT) as load:
        for tenant, question, k in [("b", "q", 1), ("a", " ", 1), ("a", "q", 0)]:
            with pytest.raises(ValueError):
                model.rerank(tenant, question, [hit(1)], k)
        load.assert_not_called()


def test_failure_and_retry(caplog: pytest.LogCaptureFixture) -> None:
    source = Mock()
    source.retrieve.return_value = [hit(1), hit(2)]
    settings = Settings(_env_file=None, reranker_fallback=True)
    model = CrossEncoderReranker(settings)
    adapter = RerankedRetriever(source, model, settings)
    with patch(IMPORT) as load:
        encoder = load.return_value.CrossEncoder
        encoder.side_effect = RuntimeError("sensitive")
        assert adapter.retrieve("a", "q", 1) == [hit(1)]
        source.retrieve.assert_called_once_with("a", "q", 20)
        assert adapter.status == "fallback"
        encoder.side_effect = None
        encoder.return_value.predict.side_effect = [
            RuntimeError("sensitive"),
            [float("nan"), 1],
            [],
            [2, 2],
        ]
        for _ in range(3):
            assert adapter.retrieve("a", "q", 1) == [hit(1)]
            assert adapter.status == "fallback"
        assert adapter.retrieve("a", "q", 1)[0].chunk == hit(1).chunk
        assert adapter.status == "reranked"
        assert "falling back" in caplog.text and "sensitive" not in caplog.text
        strict = RerankedRetriever(
            source, model, Settings(_env_file=None, reranker_fallback=False)
        )
        with pytest.raises(RerankingError):
            strict.retrieve("a", "q")


@pytest.mark.skipif(
    os.getenv("RUN_RERANKER_SMOKE") != "1", reason="requires model weights"
)
def test_real_model() -> None:
    model = CrossEncoderReranker(Settings(_env_file=None))
    hits = model.rerank(
        "a",
        "What is the capital of France?",
        [hit(1, "Blue whales eat krill."), hit(2, "Paris is the capital of France.")],
    )
    assert hits[0].chunk.chunk_id == "2" and hits[0].score > hits[1].score
