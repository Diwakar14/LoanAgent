# Policy Search Database Schema

This schema stores versioned policy documents and the searchable chunks
created from them. Each chunk keeps its heading breadcrumb and source line
range so a search result can be traced back to the original Markdown.

## Entity relationship diagram

```mermaid
erDiagram
    POLICY_DOCUMENTS ||--o{ POLICY_CHUNKS : contains

    POLICY_DOCUMENTS {
        bigint document_id PK
        text source_path
        text title
        text policy_version
        text content_sha256
        text status
        timestamptz created_at
    }

    POLICY_CHUNKS {
        bigint chunk_id PK
        bigint document_id FK
        text chunk_key
        text content
        text_array heading_path
        tsvector search_tsv
        integer line_start
        integer line_end
        jsonb metadata
        text embedding_model
        vector_384 embedding
        timestamptz created_at
    }
```

## How it maps to the guidelines

- A document row represents one version of a source file. For example,
  `source_path` can be `data/01_loan_verification_guidelines.md` and
  `policy_version` can be `v2026.2`.
- A chunk row represents one self-contained rule or related rule group.
- `heading_path` stores the breadcrumb, for example:
  `{"2. Credit Score & Credit History Policy", "Minimum Credit Score"}`.
- `line_start` and `line_end` are optional source line numbers for locating
  the chunk in the Markdown file.
- `chunk_key` should be stable within a document version, such as
  `minimum-credit-score`.
- `metadata` is for additional structured filters, not a replacement for
  fields that are routinely queried.
- `search_tsv` is generated from the heading breadcrumb and chunk content.
  Its GIN index supports PostgreSQL full-text search.
- `embedding_model` records which model produced the vector. Use the same
  model and vector dimensions when embedding search queries.

## Versioning and indexing

`UNIQUE (source_path, policy_version)` preserves separate document versions.
The partial unique index permits only one `active` version for a given path;
mark the previous version `archived` before activating its replacement.

The schema uses `vector(384)`, suitable for models that emit 384 dimensions,
such as `all-MiniLM-L6-v2`. Change the dimension in `schema.sql` to match the
model you actually choose. This table is designed for one embedding model at
a time; re-embed the chunks when changing models.

The HNSW index supports cosine-distance search. For a very small collection,
you can defer creating it; add it when approximate nearest-neighbor search is
useful for your data volume. Heading and metadata indexes support filtered
retrieval.

## Searching

The examples below assume a `psycopg` connection named `conn`. Register the
pgvector adapter once on that connection:

```python
from pgvector import Vector
from pgvector.psycopg import register_vector

register_vector(conn)
```

### Vector similarity search

Generate `query_embedding` using the same embedding model and dimensions used
for the stored chunks. The database orders by cosine distance; smaller values
are closer matches.

```python
query_embedding = Vector([...])  # 384 floats from your embedding model

rows = conn.execute(
    """
    SELECT c.chunk_id, d.source_path, d.policy_version,
           c.heading_path, c.content, c.embedding <=> %s AS distance
    FROM policy_chunks AS c
    JOIN policy_documents AS d USING (document_id)
    WHERE d.status = 'active'
    ORDER BY c.embedding <=> %s
    LIMIT %s
    """,
    (query_embedding, query_embedding, 5),
).fetchall()
```

Add filters when appropriate. For example, constrain the search to one policy
version and section:

```python
rows = conn.execute(
    """
    SELECT c.chunk_id, d.source_path, d.policy_version,
           c.heading_path, c.content, c.embedding <=> %s AS distance
    FROM policy_chunks AS c
    JOIN policy_documents AS d USING (document_id)
    WHERE d.status = 'active'
      AND d.policy_version = %s
      AND c.heading_path @> ARRAY[%s]::text[]
    ORDER BY c.embedding <=> %s
    LIMIT %s
    """,
    (query_embedding, "v2026.2", "2. Credit Score & Credit History Policy",
     query_embedding, 5),
).fetchall()
```

The `heading_path` filter matches an exact heading element in the breadcrumb.

### Full-text search

Full-text search does not need an embedding. `websearch_to_tsquery` accepts
user-style searches such as quoted phrases and `OR`; the `simple` dictionary
does not stem words, which can be useful for policy terms and abbreviations.

```python
search_text = '"90+ DPD" OR delinquency'

rows = conn.execute(
    """
    SELECT c.chunk_id, d.source_path, d.policy_version,
           c.heading_path, c.content,
           ts_rank_cd(
               c.search_tsv,
               websearch_to_tsquery('simple', %s)
           ) AS rank
    FROM policy_chunks AS c
    JOIN policy_documents AS d USING (document_id)
    WHERE d.status = 'active'
      AND c.search_tsv @@ websearch_to_tsquery('simple', %s)
    ORDER BY rank DESC
    LIMIT %s
    """,
    (search_text, search_text, 5),
).fetchall()
```

The GIN index on `search_tsv` supports the `@@` match. Use full-text search
for exact terms, acronyms, and phrases; use vector search for semantically
similar wording.

### Hybrid search

For best coverage, retrieve candidates with both methods and combine their
ranks. Reciprocal Rank Fusion (RRF) is a simple way to combine differently
scaled vector distances and text ranks:

```sql
WITH text_query AS (
    SELECT websearch_to_tsquery('simple', %s) AS query
),
vector_candidates AS (
    SELECT c.chunk_id,
           row_number() OVER (ORDER BY c.embedding <=> %s) AS position
    FROM policy_chunks AS c
    JOIN policy_documents AS d USING (document_id)
    WHERE d.status = 'active'
    ORDER BY c.embedding <=> %s
    LIMIT 20
),
text_candidates AS (
    SELECT c.chunk_id,
           row_number() OVER (
               ORDER BY ts_rank_cd(c.search_tsv, q.query) DESC
           ) AS position
    FROM policy_chunks AS c
    JOIN policy_documents AS d USING (document_id)
    CROSS JOIN text_query AS q
    WHERE d.status = 'active'
      AND c.search_tsv @@ q.query
    ORDER BY ts_rank_cd(c.search_tsv, q.query) DESC
    LIMIT 20
),
combined AS (
    SELECT chunk_id, 1.0 / (60 + position) AS score
    FROM vector_candidates
    UNION ALL
    SELECT chunk_id, 1.0 / (60 + position) AS score
    FROM text_candidates
),
top_chunks AS (
    SELECT chunk_id, sum(score) AS score
    FROM combined
    GROUP BY chunk_id
)
SELECT c.chunk_id, d.source_path, d.policy_version,
       c.heading_path, c.content, t.score
FROM top_chunks AS t
JOIN policy_chunks AS c USING (chunk_id)
JOIN policy_documents AS d USING (document_id)
ORDER BY t.score DESC
LIMIT 5;
```

Bind parameters in SQL occurrence order. If using `psycopg`, pass the text
query once and the vector twice (the vector is used in both vector sort
expressions): `(search_text, query_embedding, query_embedding)`.
The constant `60` is the RRF rank offset; it can remain fixed while you
evaluate retrieval quality.
