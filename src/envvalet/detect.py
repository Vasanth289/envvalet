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
URL_PASSWORD_RE = re.compile(
    r"(?P<prefix>[A-Za-z][A-Za-z0-9+.\-]{0,30}://[^:/@\s]*:)(?P<pw>[^@/\s]+)@"
)

# A key segment equal to one of these (or, for the longer words, ending with one) marks a
# secret: API_KEY, GITHUB_TOKEN, DBPASSWORD, ADMIN_PIN.
_SECRET_EXACT = frozenset(
    {
        *("KEY", "KEYS", "PIN", "PASS", "PWD", "PAT", "AUTH", "DSN", "SALT", "COOKIE"),
        *("SESSION", "PRIVATE", "CRED", "CREDS"),
    }
)
_SECRET_SUFFIX = (
    "APIKEY",
    "APIKEYS",
    "TOKEN",
    "TOKENS",
    "SECRET",
    "SECRETS",
    "PASSWORD",
    "PASSWORDS",
    "PASSWD",
    "PASSPHRASE",
    "PASSCODE",
    "CREDENTIAL",
    "CREDENTIALS",
    "SIGNATURE",
    "WEBHOOK",
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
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
    key = _CAMEL.sub("_", key)  # accessKey -> access_Key
    for seg in re.split(r"[_.\-]", key.upper()):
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


# --- secrets inside commands and other free text ----------------------------------------
# The parser only sees assignments at the start of a line. These rules find secrets
# anywhere else: `a; export TOKEN=x`, `declare -x TOKEN=x`, aliases, heredocs, comments.

# One shell word: "double quoted", 'single quoted' or bare.
_WORD = r"""(?:"(?P<dq>(?:\\.|[^"\\])*)"|'(?P<sq>[^']*)'|(?P<bare>(?:\\.|[^\s;&|<>()"'`\\])+))"""
_NAMED_RULES = [
    # NAME=value, NAME+=value, --name=value
    re.compile(r"(?<![\w${\-])-*(?P<name>[A-Za-z_][\w\-]*)\+?=(?!=)" + _WORD),
    # NAME=(value value ...)
    re.compile(r"(?<![\w${])(?P<name>[A-Za-z_]\w*)\+?=\((?P<bare>[^)]+)"),
    # ${NAME:-value}
    re.compile(r"\$\{(?P<name>[A-Za-z_]\w*):?[\-=+](?P<bare>[^}\r\n]+)"),
    # --name value
    re.compile(r"(?<![\w\-])--(?P<name>[A-Za-z][\w\-]*)[ \t]+(?!-)" + _WORD),
]
# name: value, as in headers, YAML and JSON
_COLON_RULE = re.compile(
    r"""(?<![\w${\-])(?P<name>[A-Za-z][\w\-]*)(?:\\?["'][ \t]*:[ \t]*|:[ \t]+)"""
    r"""(?:\\?"(?P<dq>[^"\r\n]+)"|'(?P<sq>[^'\r\n]+)'|(?P<bare>[^\s"'`][^"'`\r\n]*))"""
)
_PLAIN_RULES = [
    # Authorization: Bearer value
    re.compile(
        r"""(?i:\bauthorization\\?["']?[ \t]*[:=][ \t]*\\?["']?(?:[a-z][\w\-]*[ \t]+)?)"""
        r"""(?P<bare>[^\s"'`\\]+)"""
    ),
    # curl -u user:value
    re.compile(
        r"""\bcurl\b[^\r\n|;]{0,500}?[ \t](?:-u|--user|-U|--proxy-user)[ \t=]*["']?[^\s:"']+:"""
        r"""(?P<bare>[^\s"'`]+)"""
    ),
    # mysql -pvalue
    re.compile(
        r"\b(?:mysql|mariadb)[^\r\n|;]{0,500}?[ \t]-p" + _WORD,
    ),
    # sshpass -p value, redis-cli -a value
    re.compile(
        r"\b(?:sshpass\b[^\r\n|;]{0,500}?[ \t]-p|redis-cli\b[^\r\n|;]{0,500}?[ \t]-a)[ \t]*" + _WORD
    ),
]
_RANDOM_WORD = re.compile(r"(?<![\w$~./+\-}])[A-Za-z0-9+/_\-.]{20,}={0,2}")
# Only references to other variables or commands: nothing secret in the text itself.
_REFERENCE = re.compile(r"(?:\$(?:\w+|[@*#?!]|\{\w+\})|[:/])+|\$\(.*|`.*", re.S)


def _random_word(word: str) -> bool:
    """Stricter than looks_random: ordinary text has long names with dots and dashes."""
    if not looks_random(word):
        return False
    return word.rstrip("=").isalnum() or (
        any(c.isupper() for c in word) and any(c.islower() for c in word)
    )


def find_embedded(text: str) -> Iterator[tuple[int, int]]:
    """Yield (start, end) for every value that looks secret inside free text."""

    def value_span(m: re.Match) -> tuple[int, int] | None:
        groups = m.groupdict()
        group = next((g for g in ("dq", "sq", "bare") if groups.get(g)), None)
        if group is None or (group != "sq" and _REFERENCE.fullmatch(m[group])):
            return None
        return m.span(group)

    for rule in _NAMED_RULES:
        pos = 0
        while m := rule.search(text, pos):
            # Go on right after the name, since a value can hold another assignment.
            pos = m.end("name")
            if (span := value_span(m)) and is_secret_key(m["name"]):
                yield span
    for m in _COLON_RULE.finditer(text):
        if not is_secret_key(m["name"]) or not (span := value_span(m)):
            continue
        # In a comment, "API key: ask Sam" is prose; "password: hunter2" isn't.
        line = text[text.rfind("\n", 0, m.start()) + 1 : m.start()].lstrip()
        if line.startswith("#") and not any(c.isdigit() for c in text[slice(*span)]):
            continue
        yield span
    for rule in _PLAIN_RULES:
        for m in rule.finditer(text):
            if span := value_span(m):
                yield span
    for m in _RANDOM_WORD.finditer(text):
        if _random_word(m[0]):
            yield m.span()
