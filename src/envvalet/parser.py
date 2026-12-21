"""Parse dotenv and shell assignment files, keeping exact source positions.

The parser never rewrites text: it records where each key and value sit in the original
string, so the masker can replace value spans and later edits can touch only the lines
they change.
"""

import re
from dataclasses import dataclass, field

_ASSIGN = re.compile(
    r"(?P<indent>[ \t]*)"
    r"(?P<comment>#[ \t]*)?"
    r"(?P<export>export[ \t]+)?"
    r"(?P<key>[A-Za-z_][A-Za-z0-9_.]*)"
    r"[ \t]*=[ \t]*"
)
_INLINE_COMMENT = re.compile(r"[ \t]+#")
_DQ_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "$": "$", "`": "`"}


@dataclass
class Assignment:
    key: str
    key_start: int  # offset of the key's first character
    value: str  # the value as a program would read it (quotes removed, escapes decoded)
    start: int  # span of the value's source text, quotes included
    end: int
    line: int  # 1-based line of the key
    end_line: int
    quote: str  # "", "'" or '"'
    exported: bool
    commented: bool  # a commented-out assignment: "# KEY=value"


@dataclass
class Document:
    text: str
    assignments: list[Assignment] = field(default_factory=list)
    # (start, end, line) of lines that are not blank, a comment or an assignment
    other_lines: list[tuple[int, int, int]] = field(default_factory=list)
    # (start, end, line) of comment lines that aren't commented-out assignments
    comment_lines: list[tuple[int, int, int]] = field(default_factory=list)

    def keys(self) -> list[str]:
        return [a.key for a in self.assignments if not a.commented]


def line_start(text: str, pos: int) -> int:
    return text.rfind("\n", 0, pos) + 1


def _line_end(text: str, pos: int) -> int:
    """Offset of the end of the line's content (before \\r\\n or \\n)."""
    nl = text.find("\n", pos)
    end = len(text) if nl == -1 else nl
    if end > pos and text[end - 1] == "\r":
        end -= 1
    return end


def next_line(text: str, pos: int) -> int:
    nl = text.find("\n", pos)
    return len(text) if nl == -1 else nl + 1


def shell_word_end(text: str, pos: int, closer: str = "") -> int:
    """Offset where the shell word starting at pos ends, following quotes, $(...), ${...},
    backticks and (arrays). With closer, the offset just after that closing character."""
    i = pos
    while i < len(text):
        c = text[i]
        if c == closer:
            return i + 1
        if c == "\\":
            i += 3 if text.startswith("\r\n", i + 1) else 2
        elif c == "'" and closer != '"':
            close = text.find("'", i + 1)
            i = len(text) if close == -1 else close + 1
        elif c in '"`' and closer != "`":
            i = shell_word_end(text, i + 1, c)
        elif text.startswith("${", i):
            i = shell_word_end(text, i + 2, "}")
        elif text.startswith("$(", i):
            i = shell_word_end(text, i + 2, ")")
        elif c == "(" and closer != '"' and (closer or i == pos):
            i = shell_word_end(text, i + 1, ")")
        elif not closer and c in " \t\r\n;&|<>()":
            return i
        else:
            i += 1
    return len(text)


def _parse_value(text: str, p: int, single_line: bool) -> tuple[str, int, str]:
    """Parse a value starting at p. Returns (value, end offset, quote char)."""
    eol = _line_end(text, p)
    q = text[p : p + 1]
    if q == "'":
        close = text.find("'", p + 1)
        if close != -1 and (not single_line or close < eol):
            return text[p + 1 : close].replace("\r\n", "\n"), close + 1, "'"
    elif q == '"':
        out: list[str] = []
        i = p + 1
        limit = eol if single_line else len(text)
        while i < limit:
            c = text[i]
            if c == "\\" and i + 1 < limit:
                out.append(_DQ_ESCAPES.get(text[i + 1], "\\" + text[i + 1]))
                i += 2
                continue
            if c == '"':
                return "".join(out).replace("\r\n", "\n"), i + 1, '"'
            out.append(c)
            i += 1
    # Unquoted, or a quote that never closes: the value runs to the end of the line,
    # stopping at an inline comment.
    raw = text[p:eol]
    m = _INLINE_COMMENT.search(raw)
    if m:
        raw = raw[: m.start()]
    raw = raw.rstrip(" \t")
    return raw, p + len(raw), ""


def parse(text: str) -> Document:
    doc = Document(text)
    pos, line = 0, 1
    while pos < len(text):
        eol = _line_end(text, pos)
        content = text[pos:eol]
        m = _ASSIGN.match(text, pos, eol)
        if m:
            commented = m.group("comment") is not None
            vstart = m.end()
            value, vend, quote = _parse_value(text, vstart, single_line=commented)
            end_line = line + text.count("\n", vstart, vend)
            doc.assignments.append(
                Assignment(
                    key=m.group("key"),
                    key_start=m.start("key"),
                    value=value,
                    start=vstart,
                    end=vend,
                    line=line,
                    end_line=end_line,
                    quote=quote,
                    exported=m.group("export") is not None,
                    commented=commented,
                )
            )
            line = end_line
            pos = next_line(text, vend)
        else:
            stripped = content.strip()
            if stripped.startswith("#"):
                doc.comment_lines.append((pos, eol, line))
            elif stripped:
                doc.other_lines.append((pos, eol, line))
            pos = next_line(text, pos)
        line += 1
    return doc
