import os
from pathlib import Path

import pytest

from envvalet.cli import main
from envvalet.files import FileKind, UnsupportedFileError, classify, read_text, write_atomic
from envvalet.installer import Env, run_command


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


@pytest.fixture
def locked(monkeypatch):
    """No new files can be created, as in a folder owned by another user."""

    def denied(*args, **kwargs):
        raise PermissionError(13, "Permission denied", ".x.envvalet-tmp")

    monkeypatch.setattr("envvalet.files.tempfile.mkstemp", denied)


def test_unwritable_folder_is_explained(tmp_path, locked):
    p = tmp_path / ".env"
    p.write_bytes(b"A=1\n")
    with pytest.raises(PermissionError) as exc:
        write_atomic(p, "A=2\n")
    assert f"no permission to create files in {tmp_path}" in str(exc.value)
    assert "envvalet-tmp" not in str(exc.value)
    assert p.read_bytes() == b"A=1\n"


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs folder permissions")
def test_really_unwritable_folder_names_its_owner(tmp_path):
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        with pytest.raises(PermissionError, match=f"belongs to '{folder.owner()}'.*ls -ld"):
            write_atomic(folder / "config.toml", "x")
    finally:
        folder.chmod(0o755)


def test_install_explains_an_unwritable_folder(tmp_path, locked):
    (tmp_path / ".codex").mkdir()
    env = Env(home=tmp_path, platform="linux", environ={}, which=lambda _: None)
    lines = []
    assert run_command("install", ["codex"], True, False, None, env=env, out=lines.append) == 1
    out = "\n".join(lines)
    assert "no permission to create files in" in out
    assert "install --agent codex" in out and "[mcp_servers.envvalet]" in out


def test_set_explains_an_unwritable_folder_without_the_value(tmp_path, locked, monkeypatch, capsys):
    monkeypatch.setattr("envvalet.cli._read_value", lambda *a: "hunter2")
    assert main(["set", "A", "--file", str(tmp_path / ".env")]) == 1
    captured = capsys.readouterr()
    assert "no permission to create files in" in captured.err
    assert "hunter2" not in captured.out + captured.err
