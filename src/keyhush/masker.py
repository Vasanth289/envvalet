"""Turn a parsed file into a view with every secret value masked.

Two passes:
1. Each assignment's value is either shown, masked whole, or (for a URL with a password)
   shown with only the password masked, according to the file's policy.
2. Everything still shown (comments, shown values, other lines) is scanned for known token
   formats and URL passwords, which are masked wherever they appear.

In .env-style files, lines that aren't assignments, blank or comments are masked whole.
"""

from dataclasses import dataclass, replace

from keyhush import detect
from keyhush.files import FileKind
from keyhush.fingerprint import Fingerprinter
from keyhush.parser import Assignment, Document

# Keys shown in clear in .env-style files. Kept minimal on purpose.
ALLOWLIST = frozenset({"PORT", "HOST", "DEBUG", "LOG_LEVEL", "NODE_ENV", "ENVIRONMENT", "TZ"})

MASK_MARKER = "<masked"


@dataclass
class KeyInfo:
    key: str
    line: int
    status: str  # "empty", "clear" (shown) or "masked"
    type: str | None
    fingerprint: str | None
    commented: bool


@dataclass
class MaskResult:
    text: str
    keys: list[KeyInfo]
    masked_count: int


def mask_token(fp: str, type_: str | None = None) -> str:
    return f"<masked:{type_} fp:{fp}>" if type_ else f"<masked fp:{fp}>"


def _is_secret(a: Assignment, kind: FileKind) -> bool:
    if kind is FileKind.SECRETS:
        return a.key.upper() not in ALLOWLIST
    return (
        detect.is_secret_key(a.key)
        or detect.token_type(a.value) is not None
        or detect.looks_random(a.value)
    )


def _url_with_only_password_secret(value: str) -> tuple[int, int] | None:
    """If value is a URL whose only secret is its password, return the password's span."""
    matches = list(detect.URL_PASSWORD_RE.finditer(value))
    if len(matches) != 1 or "?" in value or "#" in value:
        return None
    rest = value[: matches[0].start("pw")] + value[matches[0].end("pw") :]
    if detect.token_type(rest) or detect.looks_random(rest):
        return None
    return matches[0].start("pw"), matches[0].end("pw")


def _trailing_text(text: str, pos: int) -> str:
    """Non-comment text between pos and the end of its line ("" if none)."""
    nl = text.find("\n", pos)
    rest = text[pos : len(text) if nl == -1 else nl].rstrip("\r")
    stripped = rest.strip(" \t")
    return "" if not stripped or stripped.startswith("#") else rest


def _scan_shown_text(text: str, fp: Fingerprinter) -> tuple[str, int]:
    """Mask known tokens and URL passwords inside text that is otherwise shown."""
    spans: list[tuple[int, int, str]] = [
        (s, e, mask_token(fp(text[s:e]), t)) for s, e, t in detect.find_tokens(text)
    ]
    for m in detect.URL_PASSWORD_RE.finditer(text):
        s, e = m.span("pw")
        if not any(s < ee and e > ss for ss, ee, _ in spans):
            spans.append((s, e, mask_token(fp(text[s:e]))))
    if not spans:
        return text, 0
    out, last = [], 0
    for s, e, rep in sorted(spans):
        if s < last:  # overlapping matches: the earlier one already covers it
            continue
        out.append(text[last:s])
        out.append(rep)
        last = e
    out.append(text[last:])
    return "".join(out), len(spans)


def mask(doc: Document, kind: FileKind, fp: Fingerprinter) -> MaskResult:
    text = doc.text
    # (start, end, replacement) for spans decided in pass 1
    replacements: list[tuple[int, int, str]] = []
    keys: list[KeyInfo] = []

    for a in doc.assignments:
        # Text after a closing quote that isn't a comment is part of the value in shell
        # syntax (A='x'y means "xy"), so it is masked along with it.
        trailing = _trailing_text(text, a.end)
        if trailing:
            a = replace(a, value=a.value + trailing, end=a.end + len(trailing), quote="'")
        if a.value == "":
            keys.append(KeyInfo(a.key, a.line, "empty", None, None, a.commented))
            continue
        type_ = detect.token_type(a.value)
        if not _is_secret(a, kind):
            # Shown in clear; pass 2 still masks tokens and URL passwords inside it.
            keys.append(KeyInfo(a.key, a.line, "clear", type_, fp(a.value), a.commented))
            continue
        value_fp = fp(a.value)
        pw = None if type_ else _url_with_only_password_secret(a.value)
        if pw and not a.quote:
            s, e = pw
            rep = (
                text[a.start : a.start + s]
                + mask_token(fp(a.value[s:e]))
                + text[a.start + e : a.end]
            )
        else:
            rep = mask_token(value_fp, type_)
        replacements.append((a.start, a.end, rep))
        keys.append(KeyInfo(a.key, a.line, "masked", type_, value_fp, a.commented))

    if kind is FileKind.SECRETS:
        for start, end, _line in doc.other_lines:
            replacements.append((start, end, "<masked line>"))

    out: list[str] = []
    last = 0
    count = len(replacements)
    for start, end, rep in sorted(replacements):
        shown, n = _scan_shown_text(text[last:start], fp)
        out.append(shown)
        count += n
        out.append(rep)
        last = end
    shown, n = _scan_shown_text(text[last:], fp)
    out.append(shown)
    count += n
    return MaskResult("".join(out), keys, count)
