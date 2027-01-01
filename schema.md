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
        vector_512 embedding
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
- `search_tsv` is maintained by a PostgreSQL trigger from the heading
  breadcrumb and chunk content. Its GIN index supports full-text search.
- `embedding_model` records which model produced the vector. Use the same
  model and vector dimensions when embedding search queries.

## Versioning and indexing

`UNIQUE (source_path, policy_version)` preserves separate document versions.
The partial unique index permits only one `active` version for a given path;
mark the previous version `archived` before activating its replacement.

The schema uses `vector(512)` to match the currently selected embedding
output. Change the dimension in `schema.sql` and `database.py` together if
you switch to a model with a different output size. Re-embed chunks when
changing models; vectors from different models or dimensions cannot be mixed.

### Changing an existing database from 384 to 512 dimensions

Updating `schema.sql` only affects tables created from that definition; it
does not alter an existing table. Existing 384-dimensional vectors cannot be
converted into 512-dimensional vectors by a cast or padding. They must be
re-generated from each chunk's content using the 512-dimensional model.

If the existing chunk rows are disposable, back up anything you need, then
recreate `policy_chunks` from the updated schema. If the rows must be kept,
use a migration: add a separate `vector(512)` column, re-embed and populate
every row, then replace the old vector column and recreate its HNSW index.
Do not switch the application to the new dimension until all stored vectors
and the database column use it.

The HNSW index supports cosine-distance search. For a very small collection,
you can defer creating it; add it when approximate nearest-neighbor search is
useful for your data volume. Heading and metadata indexes support filtered
retrieval.

## Plain Python models

`model.py` defines `PolicyDocument` and `PolicyChunk` dataclasses that mirror
the two tables. They are data containers only; they do not connect to
PostgreSQL or perform inserts and queries. Use `psycopg` separately to persist
or retrieve their fields.

```python
from model import PolicyChunk, PolicyDocument

document = PolicyDocument(
    source_path="data/01_loan_verification_guidelines.md",
    title="Loan Verification Guidelines",
    policy_version="v2026.2",
    content_sha256="<64-character lowercase SHA-256 hex digest>",
)

chunk = PolicyChunk(
    document_id=1,
    chunk_key="minimum-credit-score",
    content="Below 620: automatic rejection, subject to the documented exception.",
    embedding_model="your-model-name",
    embedding=[0.0] * 512,
    heading_path=["Credit Score & Credit History Policy", "Minimum Credit Score"],
)
```

Database-generated values such as IDs and timestamps can remain `None` on new
objects; PostgreSQL supplies them when inserting rows. The trigger fills
`search_tsv` from the chunk content and headings. To set a custom creation
time, pass a timezone-aware `datetime` as `created_at`; the database helper
uses `now()` when the value is `None`.

## Using the database helper

Apply `schema.sql` to your PostgreSQL database first, then set `DATABASE_URL`
in the environment. The helper registers pgvector when opening a connection:

```python
from database import get_connection, insert_document, insert_chunk
from model import PolicyChunk, PolicyDocument

document = PolicyDocument(
    source_path="data/01_loan_verification_guidelines.md",
    title="Loan Verification Guidelines",
    policy_version="v2026.2",
    content_sha256="<64-character lowercase SHA-256 hex digest>",
)

with get_connection() as conn:
    saved_document = insert_document(conn, document)
    chunk = PolicyChunk(
        document_id=saved_document.document_id,
        chunk_key="minimum-credit-score",
        content="The chunk text goes here.",
        embedding_model="your-model-name",
        embedding=[0.0] * 512,
    )
    saved_chunk = insert_chunk(conn, chunk)
```

`insert_chunk()` also accepts a sequence of chunks and returns the inserted
objects in input order:

```python
with get_connection() as conn:
    saved_chunks = insert_chunk(conn, chunks)
```

The connection context commits on success and rolls back if an operation raises
an error. `search_similar()` performs vector search, and `search_full_text()`
uses PostgreSQL full-text search; both return rows as dictionaries.

## Searching

For direct SQL queries, the examples below assume a `psycopg` connection named
`conn`. Register the pgvector adapter once on that connection:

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
query_embedding = Vector([...])  # 512 floats from your embedding model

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
