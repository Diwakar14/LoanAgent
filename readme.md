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

## Chunking logic

Skip the cover and table-of-contents pages, then process each page in reading
order. Keep the current heading path in a stack and accumulate text separately.
When a new heading appears, emit the previous path and its buffered text, then
pop headings at the same or deeper level before pushing the new heading. Emit
the remaining section at end of file.

Numbered heading depth comes from its dotted parts (`1.2.1.2` is level 4).
Parenthesized list items can be nested with hyphen prefixes: `-(i)` is one
level below the current numbered heading, and `--(a)` is two levels below it.
Unprefixed lettered items are treated as headings when they start or continue
an alphabetic sequence.

Detect tables by their page bounds and append each table's extracted rows as one
body block. Do not inspect table rows for headings; this keeps the whole table
in a single chunk. For annexes, treat `ANNEX n` and the following title lines
as the parent path, then place numbered points below that heading. Ignore page
numbers and repeated page footers. The resulting chunks are written as a JSON
list to `data.json`.
