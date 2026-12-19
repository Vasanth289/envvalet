"""Which files keyhush handles, and reading them safely."""

from enum import Enum
from pathlib import Path

MAX_BYTES = 1_000_000

SHELL_RC_NAMES = frozenset(
    {
        ".bashrc",
        ".bash_profile",
        ".bash_login",
        ".profile",
        ".zshrc",
        ".zshenv",
        ".zprofile",
        ".zlogin",
        ".kshrc",
    }
)


class FileKind(Enum):
    SECRETS = "secrets"  # .env-style: every value is a secret unless allowlisted
    SHELL_RC = "shell_rc"  # mixed: mask only what looks secret


class UnsupportedFileError(ValueError):
    pass


def classify(path: Path) -> FileKind:
    """Return the kind of file, or raise UnsupportedFileError. Never guesses."""
    name = path.name.lower()
    if name in (".env", ".envrc") or name.startswith(".env.") or name.endswith(".env"):
        return FileKind.SECRETS
    if name in SHELL_RC_NAMES:
        return FileKind.SHELL_RC
    raise UnsupportedFileError(
        f"keyhush doesn't support '{path.name}'. Supported: .env files (.env, .env.*, *.env, "
        f".envrc) and shell rc files ({', '.join(sorted(SHELL_RC_NAMES))}). "
        "It refuses other files rather than risk showing a secret."
    )


def resolve(path: str) -> Path:
    return Path(path).expanduser().resolve()


def read_text(path: Path) -> str:
    """Read a supported file as text. Never returns undecodable or oversized content."""
    if not path.is_file():
        raise FileNotFoundError(f"No such file: {path}")
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path.name} is larger than {MAX_BYTES} bytes; keyhush won't read it.")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{path.name} isn't valid UTF-8 text; keyhush won't read it.") from None
