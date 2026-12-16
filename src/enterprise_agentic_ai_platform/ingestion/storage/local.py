import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

SUPPORTED_CONTENT_TYPES: dict[str, str] = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "text/markdown": "md",
    "text/html": "html",
}

TENANT_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def validate_tenant_id(tenant_id: str) -> None:
    if TENANT_PATTERN.fullmatch(tenant_id) is None:
        raise ValueError("Invalid tenant identifier")


def validate_document_id(document_id: str) -> None:
    if str(UUID(document_id)) != document_id:
        raise ValueError("Invalid document identifier")


class LocalFileStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def source_uri(
        self,
        tenant_id: str,
        document_id: str,
        content_type: str,
    ) -> str:
        validate_tenant_id(tenant_id)
        validate_document_id(document_id)

        extension = SUPPORTED_CONTENT_TYPES.get(content_type)

        if extension is None:
            raise ValueError("Unsupported content type")

        return (
            Path("raw") / tenant_id / document_id / f"source.{extension}"
        ).as_posix()

    def put(
        self,
        tenant_id: str,
        document_id: str,
        content_type: str,
        content: bytes,
    ) -> str:
        uri = self.source_uri(
            tenant_id,
            document_id,
            content_type,
        )

        destination = self.root / uri

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary_path: Path | None = None

        try:
            with NamedTemporaryFile(
                dir=destination.parent,
                prefix=".upload-",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)

                temporary.write(content)
                temporary.flush()

                os.fsync(temporary.fileno())

            os.replace(
                temporary_path,
                destination,
            )

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        return uri

    def read(
        self,
        tenant_id: str,
        document_id: str,
        content_type: str,
    ) -> bytes:
        uri = self.source_uri(
            tenant_id,
            document_id,
            content_type,
        )

        return (self.root / uri).read_bytes()

    def check_ready(self) -> None:
        raw_directory = self.root / "raw"

        raw_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        with NamedTemporaryFile(
            dir=raw_directory,
            prefix=".readiness-",
        ) as probe:
            probe.write(b"ready")
            probe.flush()
