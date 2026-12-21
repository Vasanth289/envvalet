"""Which files envvalet handles, and reading them safely."""

import os
import shlex
import stat
import sys
import tempfile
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
        f"envvalet doesn't support '{path.name}'. Supported: .env files (.env, .env.*, *.env, "
        f".envrc) and shell rc files ({', '.join(sorted(SHELL_RC_NAMES))}). "
        "It refuses other files rather than risk showing a secret."
    )


def resolve(path: str) -> Path:
    return Path(path).expanduser().resolve()


def read_text(path: Path) -> str:
    """Read a supported file as text. Never returns undecodable or oversized content."""
    return read_document(path)[0]


def read_document(path: Path) -> tuple[str, bool]:
    """Return (text, has_bom). Raises for missing, oversized or non-UTF-8 files."""
    if not path.is_file():
        raise FileNotFoundError(f"No such file: {path}")
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path.name} is larger than {MAX_BYTES} bytes; envvalet won't read it.")
    bom = data.startswith(b"\xef\xbb\xbf")
    if bom:
        data = data[3:]
    try:
        return data.decode("utf-8"), bom
    except UnicodeDecodeError:
        raise ValueError(f"{path.name} isn't valid UTF-8 text; envvalet won't read it.") from None


def newline_of(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _not_writable(path: Path) -> PermissionError:
    """A PermissionError that says who owns the folder and how to look into it."""
    folder = path.parent
    try:
        owner = f" (it belongs to '{folder.owner()}')"
    except (OSError, KeyError, NotImplementedError):  # NotImplementedError: Windows
        owner = ""
    msg = f"no permission to create files in {folder}{owner}, so {path.name} wasn't changed."
    if os.name == "posix":
        msg += (
            f" Check with: ls -lde {shlex.quote(str(folder))}"
            if sys.platform == "darwin"
            else f" Check with: ls -ld {shlex.quote(str(folder))}"
        )
    return PermissionError(msg)


def write_atomic(path: Path, text: str, bom: bool = False) -> None:
    """Replace path's content in one step, keeping its permissions (new files get 0600)."""
    data = (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    try:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".envvalet-tmp")
    except PermissionError:
        raise _not_writable(path) from None
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
