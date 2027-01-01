import os
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, overload

import psycopg
from psycopg import sql
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from model import PolicyChunk, PolicyDocument


EMBEDDING_DIMENSION = 512


def get_connection() -> psycopg.Connection[dict[str, Any]]:
    """Open a configured PostgreSQL connection with pgvector support."""

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set the DATABASE_URL environment variable.")

    conn = psycopg.connect(database_url, row_factory=dict_row)
    register_vector(conn)
    return conn


def insert_document(
    conn: psycopg.Connection[dict[str, Any]],
    document: PolicyDocument,
) -> PolicyDocument:
    """Insert a policy document and return a copy with database-generated fields."""
    row = conn.execute(
        """
        INSERT INTO policy_documents
            (source_path, title, policy_version, content_sha256, status, created_at, doc_type)
        VALUES (%s, %s, %s, %s, %s, COALESCE(%s::timestamptz, now()), %s)
        RETURNING document_id, created_at
        """,
        (
            document.source_path,
            document.title,
            document.policy_version,
            document.content_sha256,
            document.status,
            document.created_at,
            document.doc_type,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("Inserting the policy document returned no row.")

    return replace(
        document,
        document_id=row["document_id"],
        created_at=row["created_at"],
    )


@overload
def insert_chunk(
    conn: psycopg.Connection[dict[str, Any]],
    chunk: PolicyChunk,
) -> PolicyChunk:
    ...


@overload
def insert_chunk(
    conn: psycopg.Connection[dict[str, Any]],
    chunk: Sequence[PolicyChunk],
) -> list[PolicyChunk]:
    ...


def insert_chunk(
    conn: psycopg.Connection[dict[str, Any]],
    chunk: PolicyChunk | Sequence[PolicyChunk],
) -> PolicyChunk | list[PolicyChunk]:
    """Insert one chunk or a batch and return copies with database fields."""
    single_chunk = isinstance(chunk, PolicyChunk)
    chunks = [chunk] if single_chunk else list(chunk)
    if not chunks:
        return []

    for item in chunks:
        if len(item.embedding) != EMBEDDING_DIMENSION:
            raise ValueError(
                f"Expected a {EMBEDDING_DIMENSION}-dimension embedding, "
                f"got {len(item.embedding)}."
            )

    row_placeholders = sql.SQL(", ").join(
        sql.SQL("(")
        + sql.SQL(", ").join(sql.Placeholder() for _ in range(10))
        + sql.SQL(")")
        for _ in chunks
    )
    query = sql.SQL(
        """
        INSERT INTO policy_chunks
            (document_id, chunk_key, content, heading_path, line_start,
             line_end, metadata, embedding_model, embedding, created_at)
        VALUES {}
        RETURNING document_id, chunk_key, chunk_id,
                  search_tsv::text AS search_tsv, created_at
        """
    ).format(row_placeholders)
    params = tuple(
        value
        for item in chunks
        for value in (
            item.document_id,
            item.chunk_key,
            item.content,
            item.heading_path,
            item.line_start,
            item.line_end,
            Jsonb(item.metadata),
            item.embedding_model,
            Vector(item.embedding),
            item.created_at,
        )
    )
    rows = conn.execute(query, params).fetchall()
    rows_by_key = {
        (row["document_id"], row["chunk_key"]): row
        for row in rows
    }
    if len(rows_by_key) != len(chunks):
        raise RuntimeError(
            "Bulk chunk insert returned an unexpected number of rows."
        )

    inserted_chunks = [
        replace(
            item,
            chunk_id=rows_by_key[(item.document_id, item.chunk_key)]["chunk_id"],
            search_tsv=rows_by_key[(item.document_id, item.chunk_key)]["search_tsv"],
            created_at=rows_by_key[(item.document_id, item.chunk_key)]["created_at"],
        )
        for item in chunks
    ]
    return inserted_chunks[0] if single_chunk else inserted_chunks


def search_similar(
    conn: psycopg.Connection[dict[str, Any]],
    query_embedding: list[float],
    *,
    limit: int = 5,
    document_id: int | None = None,
    policy_version: str | None = None,
    heading: str | None = None,
) -> list[dict[str, Any]]:
    """Find active policy chunks nearest to an embedding using cosine distance."""
    if len(query_embedding) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Expected a {EMBEDDING_DIMENSION}-dimension embedding, "
            f"got {len(query_embedding)}."
        )
    if limit < 1:
        raise ValueError("limit must be at least 1.")

    query = Vector(query_embedding)
    rows = conn.execute(
        """
        SELECT c.chunk_id,
               c.chunk_key, c.heading_path, c.content,
               c.embedding <=> %s AS distance
        FROM policy_chunks AS c
        JOIN policy_documents AS d USING (document_id)
        WHERE d.status = 'active'
          AND (%s::bigint IS NULL OR d.document_id = %s)
          AND (%s::text IS NULL OR d.policy_version = %s)
          AND (%s::text IS NULL OR c.heading_path @> ARRAY[%s]::text[])
        ORDER BY c.embedding <=> %s
        LIMIT %s
        """,
        (
            query,
            document_id,
            document_id,
            policy_version,
            policy_version,
            heading,
            heading,
            query,
            limit,
        ),
    ).fetchall()
    return list(rows)


def search_full_text(
    conn: psycopg.Connection[dict[str, Any]],
    search_text: str,
    *,
    limit: int = 5,
    policy_version: str | None = None,
) -> list[dict[str, Any]]:
    """Search active chunks with PostgreSQL full-text search."""
    if limit < 1:
        raise ValueError("limit must be at least 1.")

    rows = conn.execute(
        """
        SELECT c.chunk_id, c.document_id, d.source_path, d.policy_version,
               c.chunk_key, c.heading_path, c.content, c.line_start, c.line_end,
               c.metadata, c.embedding_model,
               ts_rank_cd(
                   c.search_tsv,
                   websearch_to_tsquery('simple', %s)
               ) AS rank
        FROM policy_chunks AS c
        JOIN policy_documents AS d USING (document_id)
        WHERE d.status = 'active'
          AND c.search_tsv @@ websearch_to_tsquery('simple', %s)
          AND (%s::text IS NULL OR d.policy_version = %s)
        ORDER BY rank DESC
        LIMIT %s
        """,
        (search_text, search_text, policy_version, policy_version, limit),
    ).fetchall()
    return list(rows)
