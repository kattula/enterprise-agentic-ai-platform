from hashlib import sha256
from pathlib import Path

import yaml  # type: ignore[import-untyped]

from .models import (
    Document,
    EvaluationConfiguration,
    EvaluationDataset,
    EvaluationQuery,
    Model,
)


def configuration(path: Path) -> EvaluationConfiguration:
    return EvaluationConfiguration.model_validate(
        yaml.safe_load(path.read_text(encoding="utf8"))
    )


def read_rows[T: Model](data: bytes, model: type[T]) -> list[T]:
    rows = []
    for number, line in enumerate(data.splitlines(), 1):
        if line.strip():
            try:
                rows.append(model.model_validate_json(line))
            except ValueError as exc:
                raise ValueError(f"Invalid {model.__name__} at line {number}") from exc
    return rows


def load_dataset(c: EvaluationConfiguration) -> EvaluationDataset:
    questions = c.dataset.read_bytes()
    corpus = c.corpus.read_bytes()
    return EvaluationDataset(
        queries=read_rows(questions, EvaluationQuery),
        documents=read_rows(corpus, Document),
        dataset_hash=sha256(questions).hexdigest(),
        corpus_hash=sha256(corpus).hexdigest(),
    )
