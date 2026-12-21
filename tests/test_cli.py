import subprocess
import sys

import pytest

from envvalet.cli import main
from envvalet.parser import parse
from tests import fakes


def envvalet(*args: str, stdin: str = "", env_home=None):
    env = None
    if env_home:
        import os

        env = {**os.environ, "ENVVALET_HOME": str(env_home)}
    return subprocess.run(
        [sys.executable, "-m", "envvalet", *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
    )


def test_set_from_stdin_adds_key_and_never_prints_value(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("PORT=1\n", encoding="utf-8", newline="\n")
    secret = fakes.openai()
    r = envvalet(
        "set",
        "OPENAI_API_KEY",
        "--file",
        str(env_file),
        "--stdin",
        stdin=secret + "\n",
        env_home=tmp_path,
    )
    assert r.returncode == 0, r.stderr
    assert secret not in r.stdout + r.stderr
    assert "Set OPENAI_API_KEY" in r.stdout and "fingerprint" in r.stdout
    doc = parse(env_file.read_text(encoding="utf-8"))
    assert [(a.key, a.value) for a in doc.assignments] == [
        ("PORT", "1"),
        ("OPENAI_API_KEY", secret),
    ]


def test_set_replaces_existing_value(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("A=old # keep\n", encoding="utf-8", newline="\n")
    r = envvalet(
        "set", "A", "--file", str(env_file), "--stdin", stdin="new value", env_home=tmp_path
    )
    assert r.returncode == 0
    assert "Replaced A" in r.stdout
    assert env_file.read_text(encoding="utf-8") == "A='new value' # keep\n"


def test_set_refuses_empty_value_and_unsupported_file(tmp_path):
    r = envvalet("set", "A", "--file", str(tmp_path / ".env"), "--stdin", stdin="\n")
    assert r.returncode == 1
    assert not (tmp_path / ".env").exists()
    r = envvalet("set", "A", "--file", str(tmp_path / "config.json"), "--stdin", stdin="x")
    assert r.returncode == 2
    assert "doesn't support" in r.stderr


def test_set_without_terminal_requires_stdin_flag(tmp_path):
    r = envvalet("set", "A", "--file", str(tmp_path / ".env"))
    assert r.returncode != 0
    assert "--stdin" in r.stderr


def test_set_on_empty_key_says_set(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("A=\n", encoding="utf-8", newline="\n")
    r = envvalet("set", "A", "--file", str(env_file), "--stdin", stdin="v", env_home=tmp_path)
    assert r.returncode == 0
    assert r.stdout.startswith("Set A in ")
    assert env_file.read_text(encoding="utf-8") == "A=v\n"


def test_set_refuses_a_shared_line_before_asking(tmp_path, monkeypatch, capsys):
    f = tmp_path / ".zshrc"
    original = "export A=1; export API_TOKEN=abc\n"
    f.write_text(original, encoding="utf-8", newline="\n")
    monkeypatch.setattr("envvalet.cli._read_value", lambda *a: pytest.fail("asked for the value"))
    assert main(["set", "A", "--file", str(f)]) == 2
    assert "Nothing was changed" in capsys.readouterr().err
    assert f.read_text(encoding="utf-8") == original
