import pytest

from enterprise_agentic_ai_platform.ingestion.storage.contracts import (
    IngestionConflict,
)


def test_default_conflict_code() -> None:
    error = IngestionConflict("Generic conflict")

    assert error.code == "INGESTION_CONFLICT"
    assert str(error) == "Generic conflict"


@pytest.mark.parametrize(
    "code",
    [
        "CHUNK_CONFIGURATION_CONFLICT",
        "INGESTION_IN_PROGRESS",
        "DOCUMENT_PREVIOUSLY_FAILED",
    ],
)
def test_custom_conflict_code(code: str) -> None:
    error = IngestionConflict("Document conflict", code=code)

    assert error.code == code
    assert str(error) == "Document conflict"


def test_conflict_is_runtime_error() -> None:
    with pytest.raises(RuntimeError):
        raise IngestionConflict("Document conflict")
