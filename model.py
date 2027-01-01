from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class PolicyDocument:
    """Plain Python representation of a row in policy_documents."""

    source_path: str
    title: str
    policy_version: str
    content_sha256: str
    status: str = "active"
    doc_type: str = "pdf"
    document_id: int | None = None
    created_at: datetime | None = None


@dataclass
class PolicyChunk:
    """Plain Python representation of a row in policy_chunks."""

    document_id: int
    chunk_key: str
    content: str
    embedding_model: str
    embedding: list[float]
    heading_path: list[str] = field(default_factory=list)
    line_start: int | None = None
    line_end: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    chunk_id: int | None = None
    search_tsv: str | None = None
    created_at: datetime | None = None