-- Policy-document storage and retrieval schema.
-- embedding is configured for 512-dimensional vectors; change this to match
-- the embedding model used by both the indexing and search pipelines.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE policy_documents (
    document_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_path text NOT NULL,
    title text NOT NULL,
    policy_version text NOT NULL,
    content_sha256 text NOT NULL
        CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_path, policy_version)
);

CREATE UNIQUE INDEX policy_documents_one_active_version_idx
    ON policy_documents (source_path)
    WHERE status = 'active';

CREATE TABLE policy_chunks (
    chunk_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL
        REFERENCES policy_documents (document_id) ON DELETE CASCADE,
    chunk_key text NOT NULL,
    content text NOT NULL,
    heading_path text[] NOT NULL DEFAULT '{}',
    search_tsv tsvector NOT NULL,
    line_start integer,
    line_end integer,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    embedding_model text NOT NULL,
    embedding vector(512) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, chunk_key),
    CHECK (
        (line_start IS NULL AND line_end IS NULL)
        OR (
            line_start IS NOT NULL
            AND line_end IS NOT NULL
            AND line_start > 0
            AND line_end >= line_start
        )
    )
);

CREATE OR REPLACE FUNCTION update_policy_chunks_search_tsv()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.search_tsv := to_tsvector(
        'simple'::regconfig,
        array_to_string(NEW.heading_path, ' ') || ' ' || NEW.content
    );
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS policy_chunks_search_tsv_trigger ON policy_chunks;
CREATE TRIGGER policy_chunks_search_tsv_trigger
BEFORE INSERT OR UPDATE
ON policy_chunks
FOR EACH ROW
EXECUTE FUNCTION update_policy_chunks_search_tsv();

CREATE INDEX policy_chunks_document_id_idx
    ON policy_chunks (document_id);

CREATE INDEX policy_chunks_heading_path_idx
    ON policy_chunks USING gin (heading_path);

CREATE INDEX policy_chunks_search_tsv_idx
    ON policy_chunks USING gin (search_tsv);

CREATE INDEX policy_chunks_metadata_idx
    ON policy_chunks USING gin (metadata jsonb_path_ops);

-- Add after there are enough chunks for approximate nearest-neighbor search
-- to be useful. For a small collection, an exact scan is often simpler.
CREATE INDEX policy_chunks_embedding_hnsw_idx
    ON policy_chunks USING hnsw (embedding vector_cosine_ops);
