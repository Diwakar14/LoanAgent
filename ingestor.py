
from hashlib import sha256
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
import database
import embedder
from model import PolicyChunk, PolicyDocument
from pdf_parser import PDFChunker
from md_parser import MarkdownChunker

class DocType:
    PDF = "pdf"
    MD = "md"


def insert_policy_document(
    conn: psycopg.Connection[dict[str, Any]],
    document_path: str,
    title: str,
    policy_version: str,
    status: str,
    doc_type: str,
) -> PolicyDocument:
    '''Insert a policy document into the database and return the inserted document with database-generated fields.'''

    source_path = Path(document_path)
    document = PolicyDocument(
        title=title,
        source_path=source_path.as_posix(),
        status=status,
        policy_version=policy_version,
        doc_type=doc_type,
        content_sha256=sha256(source_path.read_bytes()).hexdigest(),
    )

    return database.insert_document(conn, document)


def insert_policy_chunks(
    conn: psycopg.Connection[dict[str, Any]],
    document_path: str,
    document_id: int,
    doc_type: str,
) -> list[PolicyChunk]:
    '''Chunk the PDF/MD and insert the chunks into the database."""'''

    if doc_type == DocType.PDF:
        chunker = PDFChunker(document_path)
        chunks = chunker.chunk(start_page=4, end_page=45)
    elif doc_type == DocType.MD:
        chunker = MarkdownChunker(document_path)
        chunks = chunker.chunk()
    else:
        raise ValueError(f"Unsupported document type: {doc_type}")

    chunked_data = []
    for chunk in chunks:
        embedded_chunk = embedder.get_embeddings(chunk.get('chunk'))
        heading_path = chunk.get('heading_path')
        content = chunk.get('content')
        chunk_key = chunk.get('breadcrumb')

        chunk_model = PolicyChunk(
            document_id=document_id,
            heading_path=heading_path,
            chunk_key=chunk_key,
            content=content,
            embedding_model='llama_cpp',
            embedding=embedded_chunk,  # 512-dimensional embedding
            line_start=1,
            line_end=10,
            metadata={'source': doc_type},
            created_at=datetime.now()
        )
        chunked_data.append(chunk_model)

    return database.insert_chunk(conn, chunked_data)


def ingest_policy_document(
    document_path: str,
    title: str,
    policy_version: str,
    status: str,
    doc_type: str,
) -> None:
    """Ingest a policy document and its chunks into the database."""

    with database.get_connection() as conn:
        policy_doc = insert_policy_document(
            conn,
            document_path,
            title,
            policy_version,
            status,
            doc_type,
        )
        if policy_doc.document_id is None:
            raise RuntimeError("Inserted policy document has no document ID.")

        inserted_chunks = insert_policy_chunks(
            conn,
            document_path,
            document_id=policy_doc.document_id,
            doc_type=doc_type,
        )

    print(
        f"Inserted document {policy_doc.document_id} and "
        f"{len(inserted_chunks)} chunks."
    )