"""Rules that decide whether a value is a secret."""

import math
import re
from collections import Counter
from collections.abc import Iterator

# Known token formats, most specific first. Names appear in the masked view.
_TOKEN_RULES: list[tuple[str, str]] = [
    ("private-key", r"-----BEGIN[A-Z ]*PRIVATE KEY-----"),
    ("anthropic-key", r"sk-ant-(?:api|admin)\d\d-[A-Za-z0-9_\-]{20,}"),
    ("openai-key", r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}"),
    ("aws-access-key", r"(?:AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16}"),
    ("github-token", r"(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})"),
    ("gitlab-token", r"glpat-[A-Za-z0-9_\-]{20,}"),
    ("stripe-live-key", r"(?:sk|rk)_live_[A-Za-z0-9]{10,}"),
    ("stripe-test-key", r"(?:sk|rk)_test_[A-Za-z0-9]{10,}"),
    ("stripe-webhook-secret", r"whsec_[A-Za-z0-9]{20,}"),
    ("slack-token", r"xox[abposr]-[A-Za-z0-9\-]{10,}"),
    ("slack-webhook", r"https://hooks\.slack\.com/services/[A-Za-z0-9/_\-]+"),
    ("google-api-key", r"AIza[A-Za-z0-9_\-]{35}"),
    ("huggingface-token", r"hf_[A-Za-z0-9]{30,}"),
    ("sendgrid-key", r"SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}"),
    ("npm-token", r"npm_[A-Za-z0-9]{36}"),
    ("pypi-token", r"pypi-[A-Za-z0-9_\-]{50,}"),
    ("jwt", r"eyJ[A-Za-z0-9_\-]{5,}\.eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]+"),
]
_TOKEN_RE = re.compile(
    "|".join(f"(?P<t{i}>(?<![A-Za-z0-9]){rx})" for i, (_, rx) in enumerate(_TOKEN_RULES))
)

# user:password@ inside a URL
URL_PASSWORD_RE = re.compile(r"(?P<prefix>[A-Za-z][A-Za-z0-9+.\-]*://[^:/@\s]*:)(?P<pw>[^@/\s]+)@")

# A key segment equal to one of these (or, for the longer words, ending with one) marks a
# secret: API_KEY, GITHUB_TOKEN, DBPASSWORD, ADMIN_PIN.
_SECRET_EXACT = frozenset(
    {"KEY", "PIN", "PASS", "PWD", "AUTH", "DSN", "SALT", "COOKIE", "SESSION", "PRIVATE"}
)
_SECRET_SUFFIX = (
    "APIKEY",
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "CREDENTIAL",
    "CREDENTIALS",
    "SIGNATURE",
    "WEBHOOK",
)
_RANDOM_CHARS = re.compile(r"[A-Za-z0-9+/=_\-.]+")


def find_tokens(text: str) -> Iterator[tuple[int, int, str]]:
    """Yield (start, end, type) for every known token format in text."""
    for m in _TOKEN_RE.finditer(text):
        name = _TOKEN_RULES[int(m.lastgroup[1:])][0]
        yield m.start(), m.end(), name


def token_type(value: str) -> str | None:
    m = _TOKEN_RE.search(value)
    return _TOKEN_RULES[int(m.lastgroup[1:])][0] if m else None


def is_secret_key(key: str) -> bool:
    for seg in key.upper().replace(".", "_").split("_"):
        if seg in _SECRET_EXACT or seg.endswith(_SECRET_SUFFIX):
            return True
    return False


def entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


def looks_random(value: str) -> bool:
    """A long, unbroken, high-entropy string such as an unknown API token."""
    if len(value) < 20 or value[0] in "/~." or "://" in value:
        return False
    if not _RANDOM_CHARS.fullmatch(value):
        return False
    if not (any(c.isdigit() for c in value) and any(c.isalpha() for c in value)):
        return False
    return entropy(value) >= 3.5
