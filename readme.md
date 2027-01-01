initial

class Stack{
type:'header',
key:12,
value:34
}

->stack is empty

check if the line is a section header using the map and stack is either empty or top most item is a content
if yes:

    when empty
        insert it in the stack

    when not and top is content
        push the object
        clean the top header
        insert new header in the stack
    when not and top is header
        insert it

else:
anything after that is the content of that section
keep pushing the lines in the stack

Now the 1st section is completed.
and the header check encounters another header.
Then how do we decide that it is

->insert 1st item in the stack
->

## PDF chunking

`pdf_parser.py` exposes a `PDFChunker` class for reusing the PDF chunker from
other Python code. Its `chunk()` method returns a list of chunks, each with
`chunk`, `content`, `breadcrumb`, and `heading_path` fields. Page numbers are
one-based and inclusive; by default, every page is parsed. Use `start_page`
and `end_page` only when a PDF has pages you want to exclude.

```python
from pdf_parser import PDFChunker

chunker = PDFChunker("path/to/document.pdf")
chunks = chunker.chunk()
```

The optional page range can be passed when chunking:

```python
chunks = chunker.chunk(start_page=2, end_page=20)
```

The class only extracts chunks; the calling code decides what to do with them,
such as saving the list as JSON or storing it in PostgreSQL.

Keep the current heading path in a stack and accumulate text separately. When
a new heading appears, emit the previous path and its buffered text, then pop
headings at the same or deeper level before pushing the new heading. Emit the
remaining section at end of file.

Numbered heading depth comes from its dotted parts (`1.2.1.2` is level 4).
Parenthesized list items can be nested with hyphen prefixes: `-(i)` is one
level below the current numbered heading, and `--(a)` is two levels below it.
Unprefixed lettered items are treated as headings when they start or continue
an alphabetic sequence.

Detect tables by their page bounds and append each table's extracted rows as
one body block. Do not inspect table rows for headings; this keeps the whole
table in a single chunk. Ignore page numbers and repeated page footers.

## Markdown chunking

`md_parser.py` exposes a `MarkdownChunker` class, similar to `PDFChunker`. Its
`chunk()` method returns the same fields as the PDF chunker and prefixes each
`chunk` with its heading breadcrumb, making either parser's output suitable
for the same embedding pipeline. A leading level-one heading is treated as
the document title and excluded from chunk content and breadcrumbs. Each
top-level list item becomes its own chunk, and its text before the first colon
is added to the breadcrumb. Indented nested items stay with their parent item.

```python
from md_parser import MarkdownChunker

chunker = MarkdownChunker("data/01_loan_verification_guidelines.md")
chunks = chunker.chunk()
```
