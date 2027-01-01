import re
from pathlib import Path
from typing import TypedDict

from bs4 import BeautifulSoup
import markdown


class MdChunk(TypedDict):
    """One extracted Markdown chunk and its heading breadcrumb."""

    chunk: str
    breadcrumb: str
    content: str
    heading_path: list[str]


_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*#*\s*$")
_TOP_LEVEL_LIST_ITEM_RE = re.compile(r"^(?:[-+*]|\d+[.)])[ \t]+")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_CLOSING_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")


def _markdown_to_text(markdown_text: str) -> str:
    """Convert Markdown body text to whitespace-normalized plain text."""
    html = markdown.markdown(
        markdown_text,
        extensions=["fenced_code", "tables"],
    )
    return " ".join(BeautifulSoup(html, "html.parser").stripped_strings)


def _list_item_title(line: str) -> str | None:
    item_text = _TOP_LEVEL_LIST_ITEM_RE.sub("", line, count=1).strip()
    title, separator, _ = item_text.partition(":")
    if not separator:
        title = item_text
    plain_title = _markdown_to_text(title)
    return plain_title or None


def parse_markdown_to_chunks(markdown_text: str) -> list[MdChunk]:
    """Split Markdown into PDF-shaped chunks, excluding a leading H1 document title."""
    lines = markdown_text.splitlines()
    document_title_index: int | None = None
    for index, line in enumerate(lines):
        if line.strip():
            first_heading = _HEADING_RE.match(line)
            if first_heading is not None and len(first_heading.group(1)) == 1:
                document_title_index = index
            break

    chunks: list[MdChunk] = []
    body_lines: list[str] = []
    heading_path: list[tuple[int, str]] = []
    point_title: str | None = None
    fence_character: str | None = None
    fence_length = 0

    def emit_chunk() -> None:
        content = _markdown_to_text("\n".join(body_lines))
        body_lines.clear()
        if not content:
            return

        titles = [title for _, title in heading_path]
        if point_title is not None:
            titles.append(point_title)
        breadcrumb = " / ".join(titles)
        chunk_text = "\n".join(part for part in (breadcrumb, content) if part)
        chunks.append(
            MdChunk(
                chunk=chunk_text,
                breadcrumb=breadcrumb,
                content=content,
                heading_path=titles,
            )
        )

    for index, line in enumerate(lines):
        if index == document_title_index:
            continue

        if fence_character is not None:
            body_lines.append(line)
            closing_fence = _CLOSING_FENCE_RE.match(line)
            if (
                closing_fence is not None
                and closing_fence.group(1)[0] == fence_character
                and len(closing_fence.group(1)) >= fence_length
            ):
                fence_character = None
                fence_length = 0
            continue

        opening_fence = _FENCE_RE.match(line)
        if opening_fence is not None:
            marker = opening_fence.group(1)
            fence_character = marker[0]
            fence_length = len(marker)
            body_lines.append(line)
            continue

        heading = _HEADING_RE.match(line)
        if heading is None:
            if _TOP_LEVEL_LIST_ITEM_RE.match(line):
                emit_chunk()
                point_title = _list_item_title(line)
            body_lines.append(line)
            continue

        emit_chunk()
        point_title = None
        depth = len(heading.group(1))
        title = heading.group(2).strip()
        while heading_path and heading_path[-1][0] >= depth:
            heading_path.pop()
        heading_path.append((depth, title))

    emit_chunk()
    return chunks


class MarkdownChunker:
    """Read and chunk a Markdown file for use by other modules."""

    def __init__(self, markdown_path: str | Path) -> None:
        self.markdown_path = Path(markdown_path)

    def chunk(self) -> list[MdChunk]:
        """Read the Markdown file as UTF-8 and return its chunks."""
        markdown_text = self.markdown_path.read_text(encoding="utf-8")
        return parse_markdown_to_chunks(markdown_text)
