from unittest.mock import Mock, patch

import httpx
import pytest
from pydantic import ValidationError

from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.embeddings.sentence_transformer import (
    PREFIX,
    SentenceTransformerEmbeddingProvider,
    TokenLimitExceeded,
)
from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.rag.generation import (
    FakeProvider,
    Generation,
    OpenAIProvider,
)
from enterprise_agentic_ai_platform.rag.service import GenerationError, query
from enterprise_agentic_ai_platform.retrieval.vector import Hit


def test_model() -> None:
    with patch(
        "enterprise_agentic_ai_platform.embeddings.sentence_transformer.import_module"
    ) as module:
        model = module.return_value.SentenceTransformer.return_value
        model.max_seq_length = 512
        model.get_embedding_dimension.return_value = 384
        model.tokenizer.return_value = {"input_ids": [[1] * 512]}
        model.encode.return_value.tolist.return_value = [[1.0] + [0.0] * 383]
        provider = SentenceTransformerEmbeddingProvider()
        assert len(provider.embed_query("abc")) == 384
        assert model.encode.call_args.args[0] == [PREFIX + "abc"]
        assert model.encode.call_args.kwargs["normalize_embeddings"]
        model.tokenizer.return_value = {"input_ids": [[1] * 513]}
        with pytest.raises(TokenLimitExceeded):
            provider.embed_documents(["too long"])
        model.max_seq_length = 256
        with pytest.raises(ValueError):
            SentenceTransformerEmbeddingProvider()


def test_budget_and_citations() -> None:
    s = Settings(_env_file=None, rag_max_context_tokens=60)

    def hit(key: str, text: str) -> Hit:
        return Hit(
            ChunkRecord(
                key, "doc", "a", 0, text, 1, None, 0, 0, len(text), "fixed", "1"
            ),
            0.8,
        )

    r = Mock()
    p = Mock()
    r.retrieve.return_value = [hit("large", "界" * 40)]
    assert not query("a", "?", 2, r, p, s).citations
    p.generate.assert_not_called()
    r.retrieve.return_value.append(hit("small", "yes"))
    answer = query("a", "?", 2, r, FakeProvider(), s)
    assert answer.answer == "yes" and answer.citations[0].chunk_id == "small"
    for ids in ([], ["large"], ["invented"], ["small", "bad"]):
        p.generate.return_value = Generation(answer="yes", citations=ids)
        with pytest.raises(GenerationError):
            query("a", "?", 2, r, p, s)
    p.generate.return_value = Generation(answer="", citations=[])
    assert not query("a", "?", 2, r, p, s).citations
    with pytest.raises(ValueError):
        query("b", "?", 2, r, p, s)


def test_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_DIMENSION", "384")
    monkeypatch.setenv("QDRANT_COLLECTION", "sample")
    assert Settings(_env_file=None).qdrant_collection == "sample"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, rag_top_k=21)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_context_window=1000)
    monkeypatch.setenv("EMBEDDING_DIMENSION", "768")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_compatible_provider() -> None:
    s = Settings(_env_file=None, llm_model="test", llm_base_url="http://localhost/v1/")
    with patch("httpx.post") as post:
        post.return_value = httpx.Response(
            200,
            request=httpx.Request("POST", s.llm_base_url),
            json={
                "choices": [
                    {"message": {"content": '{"answer":"yes","citations":["c"]}'}}
                ]
            },
        )
        assert OpenAIProvider(s).generate("prompt").citations == ["c"]
        assert post.call_args.args[0] == "http://localhost/v1/chat/completions"
        assert post.call_args.kwargs["timeout"] == 30
