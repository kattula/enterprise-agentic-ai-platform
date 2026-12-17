CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    source_uri TEXT NOT NULL,

    status TEXT NOT NULL CHECK (
        status IN (
            'received',
            'processing',
            'completed',
            'failed'
        )
    ),

    parser_version TEXT NOT NULL,
    chunker_version TEXT NOT NULL,
    chunking_config TEXT NOT NULL,

    metadata_json TEXT NOT NULL DEFAULT '{}',
    error_code TEXT,

    attempt_count INTEGER NOT NULL DEFAULT 0
        CHECK (attempt_count >= 0),

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    UNIQUE (tenant_id, content_hash),
    UNIQUE (tenant_id, document_id)
);


CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,

    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),

    text TEXT NOT NULL,

    page_number INTEGER CHECK (
        page_number IS NULL OR page_number > 0
    ),

    section TEXT,

    block_index INTEGER NOT NULL CHECK (block_index >= 0),

    start_char INTEGER NOT NULL CHECK (start_char >= 0),
    end_char INTEGER NOT NULL CHECK (end_char > start_char),

    strategy TEXT NOT NULL,
    chunker_version TEXT NOT NULL,

    metadata_json TEXT NOT NULL DEFAULT '{}',

    UNIQUE (
        tenant_id,
        document_id,
        chunk_index
    ),

    FOREIGN KEY (tenant_id, document_id)
        REFERENCES documents(tenant_id, document_id)
);


CREATE INDEX IF NOT EXISTS idx_documents_tenant_status
ON documents(tenant_id, status);


CREATE INDEX IF NOT EXISTS idx_chunks_tenant_document
ON chunks(tenant_id, document_id);

CREATE INDEX IF NOT EXISTS idx_documents_tenant_created
ON documents (
    tenant_id,
    created_at DESC,
    document_id DESC
);

CREATE TABLE IF NOT EXISTS bm25_tokens (
    chunk_id TEXT PRIMARY KEY REFERENCES chunks(chunk_id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    text_hash TEXT NOT NULL,
    tokens_json TEXT NOT NULL
);
