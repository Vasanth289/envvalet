"""Edits to secrets files. Every function takes the file's text and returns the new text.

No edit here can reveal a value, and `guard` refuses any result that adds a secret value
the file didn't already hold: secrets go in only through `envvalet set`, typed by the user.
"""

import re

from envvalet import detect
from envvalet.files import FileKind, newline_of
from envvalet.fingerprint import Fingerprinter
from envvalet.masker import (
    ALLOWLIST,
    MASK_MARKER,
    is_secret,
    mask,
    secret_spans,
    with_continuation,
    with_trailing_text,
)
from envvalet.parser import Assignment, line_start, next_line, parse, shell_word_end

KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_BARE_VALUE = re.compile(r"[A-Za-z0-9_./:@%+,=\-]+")


class EditError(ValueError):
    """An edit envvalet refuses. The message is safe to show to the agent."""


def check_key(key: str) -> None:
    if not KEY_RE.fullmatch(key):
        raise EditError(
            f"'{key}' isn't a valid key name (letters, digits and _; not a digit first)."
        )


def active(text: str, key: str) -> list[Assignment]:
    """The assignments of key that aren't commented out."""
    return [a for a in parse(text).assignments if a.key == key and not a.commented]


def _require(text: str, key: str) -> list[Assignment]:
    found = active(text, key)
    if not found:
        if any(a.key == key for a in parse(text).assignments):
            raise EditError(f"{key} is only present commented out.")
        raise EditError(f"{key} isn't in the file.")
    return found


# In a .env file ";" can be part of a value (Server=x;Password=y), so only a second
# declaration counts as something else on the line.
_CHAINED = re.compile(r"[;&|][ \t]*(?:export|declare|typeset|readonly)[ \t]")


def check_replaceable(text: str, key: str, kind: FileKind) -> None:
    """Refuse to replace or remove key's value when that would damage something else: other
    code on the same line, or the rest of a value that goes on over more lines."""
    for a in active(text, key):
        end = with_trailing_text(text, a).end
        if kind is FileKind.SHELL_RC:
            word_end = shell_word_end(text, a.start)
            rest = text[word_end:end].strip()
            shared = word_end > end or (rest and not rest.startswith("#"))
        else:
            shared = _CHAINED.search(text, a.end if a.quote else a.start, end)
        if shared:
            raise EditError(
                f"Line {a.line} holds more than {key}'s value, or its value goes on over more "
                "lines, so changing it here could delete something else. Nothing was changed. "
                f"Ask the user to put {key} on a line of its own in their editor first."
            )


def _check_shown_text(new_text: str, what: str) -> None:
    """Refuse text that contains a mask marker, a known token or a URL password."""
    if MASK_MARKER in new_text:
        raise EditError(f"{what} contains a masked value. Masked values can't be written back.")
    for _s, _e, type_ in detect.find_tokens(new_text):
        raise EditError(f"{what} contains what looks like a secret ({type_}). {_HOW_TO_SET}")
    if detect.URL_PASSWORD_RE.search(new_text):
        raise EditError(f"{what} contains a URL with a password. {_HOW_TO_SET}")


_HOW_TO_SET = (
    "Secret values can't be written through envvalet: add the key with an empty value, "
    "then call request_secret to get the command the user runs to type it in."
)


def guard(old_text: str, new_text: str, kind: FileKind) -> None:
    """Refuse new_text if it holds a secret value that old_text didn't.

    Checked on the whole result, so no partial edit can slip a value in.
    """
    # Any value already in the file may move or change key; only new values are checked.
    old_embedded = {old_text[s:e] for s, e, _ in secret_spans(old_text)}
    old_values = {a.value for a in _full_assignments(old_text, kind)} | old_embedded
    for a in _full_assignments(new_text, kind):
        if a.value and is_secret(a, kind) and a.value not in old_values:
            raise EditError(f"This would set a secret value for {a.key}. {_HOW_TO_SET}")
    # Secrets inside commands, comments and other text, e.g. `a; export TOKEN=x`.
    for s, e, _ in secret_spans(new_text):
        if new_text[s:e] not in old_values:
            raise EditError(f"This would add what looks like a secret value. {_HOW_TO_SET}")


def _full_assignments(text: str, kind: FileKind) -> list[Assignment]:
    return [
        with_continuation(text, with_trailing_text(text, a), kind) for a in parse(text).assignments
    ]


# --- quoting -------------------------------------------------------------------------


def quote_secret(value: str) -> str:
    """Quote a value so dotenv loaders and shells read it back literally."""
    if _BARE_VALUE.fullmatch(value):
        return value
    if "'" not in value:
        return f"'{value}'"
    escaped = re.sub(r'([\\"$`])', r"\\\1", value)
    return f'"{escaped}"'


def quote_setting(value: str) -> str:
    """Quote a non-secret setting, keeping $VAR references expandable."""
    if _BARE_VALUE.fullmatch(value):
        return value
    if "$" in value:
        return '"' + re.sub(r'([\\"])', r"\\\1", value) + '"'
    return quote_secret(value)


# --- edits ---------------------------------------------------------------------------


def add_key(
    text: str, key: str, kind: FileKind, comment: str | None = None, after_key: str | None = None
) -> str:
    check_key(key)
    if active(text, key):
        raise EditError(f"{key} is already in the file.")
    nl = newline_of(text) if text else "\n"
    block = ""
    if comment:
        if "\n" in comment or "\r" in comment:
            raise EditError("The comment must be a single line.")
        _check_shown_text(comment, "The comment")
        block += f"# {comment}{nl}"
    block += ("export " if kind is FileKind.SHELL_RC else "") + f"{key}={nl}"
    if after_key:
        anchor = _require(text, after_key)[-1]
        pos = next_line(text, with_trailing_text(text, anchor).end)
        if pos == len(text) and text and not text.endswith("\n"):
            block = nl + block
        return text[:pos] + block + text[pos:]
    if text and not text.endswith("\n"):
        block = nl + block
    return text + block


def remove_key(text: str, key: str, kind: FileKind) -> tuple[str, int]:
    """Remove every active assignment of key, including multi-line values."""
    found = _require(text, key)
    check_replaceable(text, key, kind)
    for a in reversed(found):
        a = with_trailing_text(text, a)
        text = text[: line_start(text, a.key_start)] + text[next_line(text, a.end) :]
    return text, len(found)


def rename_key(text: str, old: str, new: str) -> str:
    check_key(new)
    found = _require(text, old)
    if active(text, new):
        raise EditError(f"{new} is already in the file.")
    for a in reversed(found):
        text = text[: a.key_start] + new + text[a.key_start + len(old) :]
    return text


def set_value(text: str, key: str, value: str, kind: FileKind, *, secret: bool = False) -> str:
    """Set key's value, adding the key if missing.

    secret=False (the agent's set_value tool) only allows values the file's policy shows in
    clear; secret=True is for `envvalet set`, where the user types the value.
    """
    check_key(key)
    if not secret:
        if "\n" in value or "\r" in value:
            raise EditError("The value must be a single line.")
        probe = Assignment(key, 0, value, 0, 0, 0, 0, "", False, False)
        if is_secret(probe, kind):
            allowed = ", ".join(sorted(ALLOWLIST))
            raise EditError(
                f"{key} is treated as a secret, so its value can't be set through envvalet. "
                f"set_value works for non-secret keys ({allowed} in .env files). "
                "Call request_secret for the command the user runs to type the value in."
            )
        _check_shown_text(value, "The value")
    quoted = quote_secret(value) if secret else quote_setting(value)
    found = active(text, key)
    if not found:
        nl = newline_of(text) if text else "\n"
        prefix = "export " if kind is FileKind.SHELL_RC else ""
        lead = nl if text and not text.endswith("\n") else ""
        return f"{text}{lead}{prefix}{key}={quoted}{nl}"
    check_replaceable(text, key, kind)
    for a in reversed(found):
        a = with_trailing_text(text, a)
        text = text[: a.start] + quoted + text[a.end :]
    return text


def make_example(text: str, kind: FileKind) -> str:
    """The file with every value emptied, keeping comments and order.

    Lines that aren't assignments are dropped (in .env files they may hide values), and so
    are comments holding a known token or URL password.
    """
    doc = parse(text)
    cuts: list[tuple[int, int]] = []
    for a in doc.assignments:
        a = with_trailing_text(text, a)
        cuts.append((a.start, a.end))
    for start, end, _ in doc.other_lines:
        cuts.append((start, next_line(text, end)))
    for start, end, _ in doc.comment_lines:
        line = text[start:end]
        if secret_spans(line):
            cuts.append((start, next_line(text, end)))
    for start, end in sorted(cuts, reverse=True):
        text = text[:start] + text[end:]
    return text


def edit_view(text: str, old_text: str, new_text: str, kind: FileKind, fp: Fingerprinter) -> str:
    """Find-and-replace on the masked view, applied to the real file.

    old_text must occur exactly once in the view and lie in a shown part; masked values
    can't be touched.
    """
    if not old_text:
        raise EditError("old_text must not be empty.")
    if old_text == new_text:
        raise EditError("old_text and new_text are the same.")
    view = mask(parse(text), kind, fp)
    count = view.text.count(old_text)
    if count == 0:
        raise EditError(
            "old_text wasn't found in the file as read_file shows it (without the "
            "'# envvalet:' header line). Call read_file again and copy the text exactly."
        )
    if count > 1:
        raise EditError(
            f"old_text appears {count} times. Include more of the surrounding text so it "
            "matches once."
        )
    vstart = view.text.index(old_text)
    vend = vstart + len(old_text)
    pos = 0
    for seg in view.segments:
        seg_vstart, seg_vend = pos, pos + len(seg.text)
        pos = seg_vend
        if seg_vend <= vstart or seg_vstart >= vend:
            continue
        if seg.masked or not (seg_vstart <= vstart and vend <= seg_vend):
            raise EditError(
                "old_text overlaps a masked value, which envvalet can't change. Use "
                "rename_key or remove_key for the key, or request_secret to replace its value."
            )
        start = seg.start + (vstart - seg_vstart)
        _check_shown_text(new_text, "new_text")
        return text[:start] + new_text + text[start + len(old_text) :]
    raise EditError("old_text couldn't be located.")  # unreachable: count == 1
