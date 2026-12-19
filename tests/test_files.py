from pathlib import Path

import pytest

from envvalet.files import FileKind, UnsupportedFileError, classify, read_text


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        (".env", FileKind.SECRETS),
        (".env.local", FileKind.SECRETS),
        (".env.example", FileKind.SECRETS),
        ("prod.env", FileKind.SECRETS),
        (".envrc", FileKind.SECRETS),
        (".zshrc", FileKind.SHELL_RC),
        (".bashrc", FileKind.SHELL_RC),
        (".profile", FileKind.SHELL_RC),
    ],
)
def test_classify(name, kind):
    assert classify(Path("/x") / name) is kind


@pytest.mark.parametrize(
    "name", ["config.json", "id_rsa", "key.pem", "environment.py", "notes.txt"]
)
def test_unsupported_files_are_refused(name):
    with pytest.raises(UnsupportedFileError):
        classify(Path(name))


def test_read_text_strips_bom_and_keeps_crlf(tmp_path):
    p = tmp_path / ".env"
    p.write_bytes(b"\xef\xbb\xbfA=1\r\n")
    assert read_text(p) == "A=1\r\n"


def test_read_text_refuses_binary(tmp_path):
    p = tmp_path / ".env"
    p.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ValueError, match="UTF-8"):
        read_text(p)
