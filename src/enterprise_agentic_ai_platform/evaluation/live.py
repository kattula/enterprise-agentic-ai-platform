"""Embedded, content-addressed demo stores. Never connect to the app database."""

import json
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from qdrant_client import QdrantClient

from ..core.config import Settings
from ..embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider
from ..ingestion.normalization import normalize_text
from ..ingestion.parser_adapter import create_parser_adapter
from ..ingestion.pipeline import build_pipeline
from ..ingestion.storage import SQLiteDocumentRepository
from ..retrieval.bm25 import BM25Retriever
from ..retrieval.indexer import index_completed
from ..retrieval.pipeline import RetrievalPipeline
from ..retrieval.reranker import CrossEncoderReranker
from ..retrieval.vector import QdrantRetriever
from .adapters import PipelineAdapter
from .models import MODES, EvaluationConfiguration, EvaluationDataset

ROOT = Path("benchmarks/demo")


def identifiers(s: Settings) -> dict[str, str | float | int | bool]:
    fields = {
        k
        for k in type(s).model_fields
        if k.startswith(
            (
                "embedding_",
                "ingestion_chunk",
                "ingestion_min",
                "ingestion_max_chunks",
                "reranker_",
            )
        )
    }
    fields.update(
        {"dense_top_k", "sparse_top_k", "fused_top_k", "rrf_k", "rag_min_score"}
    )
    values = s.model_dump(include=fields)
    # Evaluation always requires a successful cross-encoder for reranked hits.
    values["reranker_enabled"] = True
    values["reranker_fallback"] = False
    values["backend"] = "embedded-v1"
    return values


def store_path(data: EvaluationDataset, s: Settings) -> Path:
    key = data.corpus_hash + json.dumps(identifiers(s), sort_keys=True)
    return ROOT / sha256(key.encode()).hexdigest()


def seed(data: EvaluationDataset, s: Settings) -> Path:
    target = store_path(data, s)
    if (target / "mapping.json").is_file():
        return target
    ROOT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ROOT) as tmp:
        root = Path(tmp)
        local = s.model_copy(
            update={"ingestion_data_dir": root, "qdrant_collection": "demo"}
        )
        pipeline = build_pipeline(local, create_parser_adapter(normalize_text))
        assert isinstance(pipeline.repository, SQLiteDocumentRepository)
        mapping: dict[str, dict[str, str]] = {}
        for doc in data.documents:
            result = pipeline.ingest(
                tenant_id=doc.tenant_id,
                filename=doc.document_id + ".txt",
                content_type="text/plain",
                content=doc.text.encode(),
            )
            if result.duplicate or not result.chunk_count:
                raise ValueError("Invalid demo content")
            mapping.setdefault(doc.tenant_id, {})[result.document.document_id] = (
                doc.document_id
            )
        embeddings = SentenceTransformerEmbeddingProvider(
            s.embedding_model, s.embedding_batch_size
        )
        with closing(QdrantClient(path=str(root / "vectors"))) as client:
            for tenant in mapping:
                index_completed(pipeline.repository, client, embeddings, local, tenant)
        (root / "mapping.json").write_text(json.dumps(mapping))
        root.rename(target)
    return target


@contextmanager
def live_adapter(
    data: EvaluationDataset, c: EvaluationConfiguration, s: Settings
) -> Iterator[PipelineAdapter]:
    root = store_path(data, s)
    if not (root / "mapping.json").is_file():
        raise ValueError("Run seed first")
    raw = json.loads((root / "mapping.json").read_text())
    mapping = {(t, d): v for t, docs in raw.items() for d, v in docs.items()}
    local = s.model_copy(
        update={
            "qdrant_collection": "demo",
            "reranker_fallback": False,
            "reranker_enabled": True,
        }
    )
    sparse = BM25Retriever(SQLiteDocumentRepository(root / "ingestion.db"))
    reranker = CrossEncoderReranker(local) if "hybrid_rerank" in c.modes else None
    with closing(QdrantClient(path=str(root / "vectors"))) as client:
        dense = None
        if any(m != "bm25" for m in c.modes):
            dense = QdrantRetriever(
                client,
                SentenceTransformerEmbeddingProvider(
                    s.embedding_model, s.embedding_batch_size
                ),
                local,
            )
        yield PipelineAdapter(
            {
                m: RetrievalPipeline(local, MODES[m], dense, sparse, reranker)
                for m in c.modes
            },
            mapping,
        )
