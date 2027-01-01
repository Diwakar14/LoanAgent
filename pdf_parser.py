import re
from pathlib import Path
from typing import TypedDict

import pdfplumber


class PdfChunk(TypedDict):
    """One extracted PDF chunk and the heading breadcrumb used for retrieval."""

    chunk: str
    breadcrumb: str
    content: str
    heading_path: list[str]


# Recognize numbered sections, lettered headings, and nested parenthesized items.
_HEADER_RE = re.compile(
    r"^\s*(?:(?P<number>\d+(?:\.\d+)+\.?|\d+\.)|"
    r"(?P<letter>[A-Z]\.)|"
    r"(?P<indent>-*)\s*(?P<item>\([ivxlcdm]+\)|\([a-z]\))"
    r")(?=\s|[A-Za-z]|$)",
    re.IGNORECASE,
)
# Map common Roman-numeral list markers to sequence values for nesting checks.
_ROMAN_VALUES = {
    "i": 1,
    "ii": 2,
    "iii": 3,
    "iv": 4,
    "v": 5,
    "vi": 6,
    "vii": 7,
    "viii": 8,
    "ix": 9,
    "x": 10,
    "xi": 11,
    "xii": 12,
    "xiii": 13,
    "xiv": 14,
    "xv": 15,
    "xvi": 16,
    "xvii": 17,
    "xviii": 18,
    "xix": 19,
    "xx": 20,
}


def _parse_heading(
    line: str,
    number_depth: int,
    list_markers: dict[int, tuple[str, int]],
) -> tuple[int, str, int, tuple[str, int] | None] | None:
    """Return a heading's depth, title, numbered depth, and list marker."""
    match = _HEADER_RE.match(line)
    if match is None:
        return None

    heading = " ".join(line.split())
    number = match.group("number")
    if number is not None:
        # Dotted section numbers define their own depth.
        number = number.rstrip(".")
        depth = len(number.split("."))
        return depth, heading, depth, None

    letter = match.group("letter")
    if letter is not None:
        # Only uppercase letter markers are treated as top-level headings.
        if not letter[0].isupper():
            return None
        return 1, heading, 1, None

    # Hyphen prefixes nest list markers below the current numbered section.
    indent = match.group("indent") or ""
    depth = number_depth + max(1, len(indent))
    label = (match.group("item") or "").strip("()").lower()
    previous = list_markers.get(depth)
    alphabetic_value = ord(label) - ord("a") + 1 if len(label) == 1 and label.isalpha() else None
    roman_value = _ROMAN_VALUES.get(label)

    if previous is not None:
        # Accept a marker continuing the alphabetic or Roman sequence.
        previous_kind, previous_value = previous
        if (
            previous_kind == "alpha"
            and alphabetic_value is not None
            and alphabetic_value == previous_value + 1
        ):
            marker = ("alpha", alphabetic_value)
            return depth, heading, number_depth, marker
        if (
            previous_kind == "roman"
            and roman_value is not None
            and roman_value == previous_value + 1
        ):
            marker = ("roman", roman_value)
            return depth, heading, number_depth, marker

    marker: tuple[str, int]
    if label == "a":
        marker = ("alpha", 1)
    elif roman_value is not None and (label == "i" or len(label) > 1):
        marker = ("roman", roman_value)
    elif indent and alphabetic_value is not None:
        marker = ("alpha", alphabetic_value)
    elif indent and roman_value is not None:
        marker = ("roman", roman_value)
    else:
        return None

    return depth, heading, number_depth, marker


def _emit_chunk(
    chunks: list[PdfChunk],
    heading_path: list[tuple[int, str]],
    body: list[str],
) -> None:
    """Append non-empty buffered text with its section breadcrumb."""
    breadcrumb = " / ".join(title for _, title in heading_path)
    text = " ".join(body).strip()
    if not text:
        return

    chunk = "\n".join(part for part in (breadcrumb, text) if part)
    chunks.append(
        {
            "chunk": chunk,
            "breadcrumb": breadcrumb,
            "content": text,
            "heading_path": [title for _, title in heading_path],
        }
    )


def _page_blocks(page):
    """Return page text and whole-table blocks in their vertical reading order."""
    tables = page.find_tables()
    table_regions = [table.bbox for table in tables]
    blocks: list[tuple[float, bool, str]] = []

    for table in tables:
        # Convert each detected table to one block so its rows stay together.
        rows = table.extract()
        table_text = "\n".join(
            " | ".join(" ".join((cell or "").split()) for cell in row).strip(" |")
            for row in rows
            if any(cell and cell.strip() for cell in row)
        )
        if table_text:
            blocks.append((table.bbox[1], True, table_text))

    for line in page.extract_text_lines():
        # Exclude lines inside table bounds; they are already in the table block.
        overlaps_table = any(
            line["bottom"] > top
            and line["top"] < bottom
            and line["x1"] > x0
            and line["x0"] < x1
            for x0, top, x1, bottom in table_regions
        )
        if not overlaps_table:
            blocks.append((line["top"], False, " ".join(line["text"].split())))

    return sorted(blocks, key=lambda block: block[0])


class PDFChunker:
    """Extract heading-aware chunks from a PDF for use by other modules."""

    def __init__(self, pdf_path: str | Path) -> None:
        self.pdf_path = Path(pdf_path)

    def chunk(
        self,
        *,
        start_page: int = 1,
        end_page: int | None = None,
    ) -> list[PdfChunk]:
        """Chunk selected pages; page numbers are one-based and inclusive.

        By default, every page is parsed.
        """
        if start_page < 1:
            raise ValueError("start_page must be at least 1.")
        if end_page is not None and end_page < start_page:
            raise ValueError("end_page must be greater than or equal to start_page.")

        chunks: list[PdfChunk] = []
        # Keep the active hierarchy separate from text waiting to be emitted.
        heading_path: list[tuple[int, str]] = []
        body: list[str] = []
        list_markers: dict[int, tuple[str, int]] = {}
        number_depth = 0

        with pdfplumber.open(self.pdf_path) as pdf:
            last_page = end_page if end_page is not None else len(pdf.pages)
            if start_page > len(pdf.pages):
                raise ValueError(
                    f"start_page ({start_page}) exceeds the PDF page count "
                    f"({len(pdf.pages)})."
                )
            if last_page > len(pdf.pages):
                raise ValueError(
                    f"end_page ({last_page}) exceeds the PDF page count "
                    f"({len(pdf.pages)})."
                )

            # Slice uses a zero-based start and exclusive end; the API is one-based
            # and inclusive so that its page numbers match what readers see.
            for page in pdf.pages[start_page - 1 : last_page]:
                for _, is_table, text in _page_blocks(page):
                    if is_table:
                        body.append(text)
                        continue

                    normalized = text
                    # Drop printed page numbers and the repeated footer from extracted text.
                    if not normalized or normalized.isdigit():
                        continue
                    if normalized.startswith("DBOD"):
                        continue

                    heading = _parse_heading(normalized, number_depth, list_markers)
                    if heading is None:
                        body.append(normalized)
                        continue

                    # Flush the current section before changing the heading hierarchy.
                    if heading_path:
                        _emit_chunk(chunks, heading_path, body)
                    body.clear()

                    depth, title, number_depth, marker = heading
                    for marker_depth in tuple(list_markers):
                        # A changed section level invalidates markers at that level and below.
                        if marker_depth >= depth:
                            del list_markers[marker_depth]
                    if marker is not None:
                        list_markers[depth] = marker

                    while heading_path and heading_path[-1][0] >= depth:
                        heading_path.pop()
                    heading_path.append((depth, title))

        if heading_path:
            # Flush the last section after the final selected PDF page.
            _emit_chunk(chunks, heading_path, body)

        return chunks
