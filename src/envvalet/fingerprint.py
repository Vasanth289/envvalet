"""Fingerprints: short keyed hashes that let an agent compare values without seeing them.

The key is 32 random bytes created on first use and stored only on this machine. Without
it a fingerprint can't be reversed or checked against guesses, even for short passwords.
"""

import hashlib
import hmac
import os
import secrets
import sys
from pathlib import Path

FP_HEX_CHARS = 6


def config_dir() -> Path:
    override = os.environ.get("ENVVALET_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "envvalet"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "envvalet"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else Path.home() / ".config") / "envvalet"


def _load_or_create_key() -> bytes:
    path = config_dir() / "fingerprint.key"
    try:
        key = path.read_bytes()
        if len(key) == 32:
            return key
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    try:
        # O_EXCL: if another envvalet process created it first, use theirs.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        return path.read_bytes()
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


class Fingerprinter:
    def __init__(self, key: bytes | None = None):
        self._key = key

    def __call__(self, value: str) -> str:
        if self._key is None:
            self._key = _load_or_create_key()
        digest = hmac.new(self._key, value.encode("utf-8"), hashlib.sha256).hexdigest()
        return digest[:FP_HEX_CHARS]
