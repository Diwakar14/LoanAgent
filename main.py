import json
import re
from pathlib import Path

import pdfplumber


# Recognize numbered sections, lettered headings, and nested parenthesized items.
HEADER_RE = re.compile(
    r"^\s*(?:(?P<number>\d+(?:\.\d+)+\.?|\d+\.)|"
    r"(?P<letter>[A-Z]\.)|"
    r"(?P<indent>-*)\s*(?P<item>\([ivxlcdm]+\)|\([a-z]\))"
    r")(?=\s|[A-Za-z]|$)",
    re.IGNORECASE,
)
# Annexes have standalone numbered points rather than dotted section numbers.
ANNEX_RE = re.compile(r"^ANNEX\s+\d+\b", re.IGNORECASE)
ANNEX_ITEM_RE = re.compile(r"^\d+\.\s+\S")
# Map common Roman-numeral list markers to sequence values for nesting checks.
ROMAN_VALUES = {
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


def parse_heading(
    line: str,
    number_depth: int,
    list_markers: dict[int, tuple[str, int]],
) -> tuple[int, str, int, tuple[str, int] | None] | None:
    """Return a heading's depth, title, numbered depth, and list marker."""
    match = HEADER_RE.match(line)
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
    roman_value = ROMAN_VALUES.get(label)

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


def emit_chunk(
    chunks,
    heading_path: list[tuple[int, str]],
    body: list[str],
) -> None:
    """Append non-empty buffered text with its section breadcrumb."""
    breadcrumb = " / ".join(title for _, title in heading_path)
    text = " ".join(body).strip()
    if not text:
        return

    chunk = "\n".join(part for part in (breadcrumb, text) if part)
    chunks.append({
        "chunk":chunk,
        "breadcrumb":breadcrumb,
        "content": text,
        "heading_path": [title for _, title in heading_path],
    })


def page_blocks(page):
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


def chunk_pdf(pdf_path: Path) -> list[str]:
    """Extract the PDF into chunks, each associated with its heading path."""
    chunks: list[str] = []
    # Keep the active hierarchy separate from text waiting to be emitted.
    heading_path: list[tuple[int, str]] = []
    body: list[str] = []
    list_markers: dict[int, tuple[str, int]] = {}
    number_depth = 0
    # Annex titles span multiple lines before the numbered points begin.
    annex_title: str | None = None
    annex_intro: list[str] = []
    in_annex = False
    annex_has_item = False

    with pdfplumber.open(pdf_path) as pdf:
        # Skip the cover and table-of-contents pages.
        for page in pdf.pages[4:45]:
            for _, is_table, text in page_blocks(page):
                if is_table:
                    if annex_title is not None:
                        # Keep paragraph references as content, not as part of the title.
                        title_lines = [line for line in annex_intro if not line.startswith("[")]
                        if title_lines:
                            heading_path[0] = (
                                1,
                                f"{annex_title}: {' - '.join(title_lines)}",
                            )
                        body.extend(line for line in annex_intro if line.startswith("["))
                        annex_title = None
                        annex_intro.clear()
                    body.append(text)
                    continue

                normalized = text
                # Drop printed page numbers and the repeated footer from extracted text.
                if not normalized or normalized.isdigit():
                    continue
                if normalized.startswith("DBOD"):
                    continue

                if ANNEX_RE.match(normalized):
                    # Start a new top-level annex and discard the previous path.
                    if heading_path:
                        emit_chunk(chunks, heading_path, body)
                    body.clear()
                    heading_path = [(1, normalized)]
                    list_markers.clear()
                    number_depth = 1
                    annex_title = normalized
                    annex_intro.clear()
                    in_annex = True
                    annex_has_item = False
                    continue

                if annex_title is not None:
                    if ANNEX_ITEM_RE.match(normalized):
                        # Join title lines to the annex breadcrumb before its first item.
                        title_lines = [
                            line for line in annex_intro if not line.startswith("[")
                        ]
                        if title_lines:
                            heading_path[0] = (
                                1,
                                f"{annex_title}: {' - '.join(title_lines)}",
                            )
                        body.extend(
                            line for line in annex_intro if line.startswith("[")
                        )
                        annex_title = None
                        annex_intro.clear()
                    else:
                        annex_intro.append(normalized)
                        continue

                if in_annex and ANNEX_ITEM_RE.match(normalized):
                    # Each numbered annex point is a separate chunk under the annex path.
                    if annex_has_item:
                        emit_chunk(chunks, heading_path, body)
                        body.clear()
                    body.append(normalized)
                    annex_has_item = True
                    continue

                heading = parse_heading(normalized, number_depth, list_markers)
                if heading is None:
                    body.append(normalized)
                    continue

                # Flush the current section before changing the heading hierarchy.
                if heading_path:
                    emit_chunk(chunks, heading_path, body)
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
        # Flush the last section after the final PDF page.
        emit_chunk(chunks, heading_path, body)

    return chunks


def main() -> None:
    """Chunk the configured PDF and save the results as JSON."""
    project_root = Path(__file__).resolve().parent
    pdf_path = project_root / "data" / "73MCLAR010710_F.pdf"
    output_path = project_root / "data.json"

    chunks = chunk_pdf(pdf_path)
    # Keep JSON readable while preserving any non-ASCII PDF text.
    output_path.write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {len(chunks)} chunks to {output_path}")


if __name__ == "__main__":
    main()
