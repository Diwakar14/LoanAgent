import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class MarkdownSection:
    """A top-level Markdown section plus its source-location metadata."""

    chunk_key: str
    content: str
    heading_path: tuple[str, ...]
    source_path: str
    line_start: int
    line_end: int

    @property
    def embedding_text(self) -> str:
        """Include the breadcrumb so an embedding retains section context."""
        breadcrumb = " > ".join(self.heading_path)
        return f"{breadcrumb}\n{self.content}"


def parse_sections(markdown_text: str, source_path: str) -> list[MarkdownSection]:
    """Build one section object for each level-two Markdown heading."""
    lines = markdown_text.splitlines()
    document_title = ""
    section_headers: list[tuple[int, str]] = []
    # Ignore heading-like lines inside fenced examples.
    fence_character: str | None = None

    for line_number, line in enumerate(lines):
        fence_match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)[0]
            if fence_character is None:
                fence_character = marker
            elif marker == fence_character:
                fence_character = None
            continue
        if fence_character is not None:
            continue

        title_match = re.match(r"^#\s+(.+?)\s*$", line)
        if title_match and not document_title:
            document_title = title_match.group(1)

        section_match = re.match(r"^##\s+(.+?)\s*$", line)
        if section_match:
            section_headers.append((line_number, section_match.group(1)))

    if not section_headers:
        raise ValueError("The Markdown document has no level-two section headings.")

    sections: list[MarkdownSection] = []
    for index, (start_index, title) in enumerate(section_headers):
        # Slice up to the next section heading; nested bullets remain together.
        end_index = (
            section_headers[index + 1][0]
            if index + 1 < len(section_headers)
            else len(lines)
        )
        content = "\n".join(lines[start_index + 1 : end_index]).strip()
        # Make a readable, repeatable key from the section heading.
        chunk_key = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
        heading_path = (
            (document_title, title) if document_title else (title,)
        )

        sections.append(
            MarkdownSection(
                chunk_key=chunk_key,
                content=content,
                heading_path=heading_path,
                source_path=source_path,
                # Convert the zero-based heading index to a one-based line number.
                line_start=start_index + 1,
                # end_index is the one-based line number of the last included line.
                line_end=end_index,
            )
        )

    return sections


def main() -> None:
    # Resolve the input from this script's folder, not the shell's current folder.
    project_root = Path(__file__).resolve().parent
    source_path = Path("data/01_loan_verification_guidelines.md")
    markdown_text = (project_root / source_path).read_text(encoding="utf-8")
    sections = parse_sections(markdown_text, source_path.as_posix())

    # Convert dataclass instances to JSON-ready dictionaries for inspection.
    print(
        json.dumps(
            [asdict(section) for section in sections],
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
