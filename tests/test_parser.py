import pytest

from envvalet.parser import parse


def one(text: str):
    doc = parse(text)
    assert len(doc.assignments) == 1, doc.assignments
    return doc, doc.assignments[0]


@pytest.mark.parametrize(
    ("line", "value", "quote"),
    [
        ("A=plain", "plain", ""),
        ("A=plain   ", "plain", ""),
        ("A=plain # comment", "plain", ""),
        ("A=has#hash", "has#hash", ""),
        ("A='single quoted # not a comment'", "single quoted # not a comment", "'"),
        ('A="double # not a comment" # comment', "double # not a comment", '"'),
        ('A="esc \\" quote \\\\ slash \\n nl"', 'esc " quote \\ slash \n nl', '"'),
        ("A=", "", ""),
        ("A = spaced", "spaced", ""),
        ("export A=exported", "exported", ""),
        ("  A=indented", "indented", ""),
        ("A=${OTHER}_suffix", "${OTHER}_suffix", ""),
        ("A='unclosed", "'unclosed", ""),
    ],
)
def test_values(line, value, quote):
    doc, a = one(line + "\n")
    assert a.key == "A"
    assert a.value == value
    assert a.quote == quote


def test_span_covers_value_source_exactly():
    text = 'X=1\nSECRET="abc def" # note\nY=2\n'
    doc = parse(text)
    a = doc.assignments[1]
    assert text[a.start : a.end] == '"abc def"'
    assert (a.line, a.end_line) == (2, 2)


def test_multiline_double_quoted_value():
    text = 'A=1\nKEY="line one\nline two\nline three"\nB=2\n'
    doc = parse(text)
    key = doc.assignments[1]
    assert key.value == "line one\nline two\nline three"
    assert (key.line, key.end_line) == (2, 4)
    assert doc.assignments[2].key == "B"
    assert doc.assignments[2].line == 5


def test_crlf_line_endings():
    text = "A=one\r\nB='two'\r\nC=three # c\r\n"
    doc = parse(text)
    assert [(a.key, a.value) for a in doc.assignments] == [
        ("A", "one"),
        ("B", "two"),
        ("C", "three"),
    ]
    assert [a.line for a in doc.assignments] == [1, 2, 3]


def test_commented_assignment_is_recorded():
    doc = parse("# OLD_KEY=value\n#   other prose here\n")
    assert len(doc.assignments) == 1
    a = doc.assignments[0]
    assert (a.key, a.value, a.commented) == ("OLD_KEY", "value", True)
    assert doc.keys() == []


def test_commented_quote_does_not_span_lines():
    doc = parse('# A="unclosed\nB=2\n')
    assert [a.key for a in doc.assignments] == ["A", "B"]


def test_other_lines():
    text = "alias ll='ls -la'\nif true; then\nfi\n\n# comment\nA=1\n"
    doc = parse(text)
    assert [text[s:e] for s, e, _ in doc.other_lines] == [
        "alias ll='ls -la'",
        "if true; then",
        "fi",
    ]
    assert [ln for _, _, ln in doc.other_lines] == [1, 2, 3]


def test_no_trailing_newline():
    doc, a = one("A=last")
    assert a.value == "last"
