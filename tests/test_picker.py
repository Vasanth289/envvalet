import io
import os
import sys

import pytest

from envvalet import picker
from envvalet.installer import run_command
from tests.test_installer import make_env

OPTIONS = ["one", "two", "three"]


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        (["enter"], []),  # nothing is selected at first
        (["toggle", "enter"], [0]),
        (["down", "toggle", "down", "toggle", "enter"], [1, 2]),
        (["up", "toggle", "enter"], [2]),
        (["toggle", "toggle", "enter"], []),
        (["all", "enter"], [0, 1, 2]),
        (["all", "down", "toggle", "enter"], [0, 2]),
        (["all", "all", "enter"], []),
        (["other", "toggle", "enter"], [0]),
        (["toggle", "cancel"], None),
        (["toggle"], None),  # input ended
    ],
)
def test_keys(keys, expected):
    screen = []
    assert picker._pick_with_keys("Which?", OPTIONS, iter(keys), screen.append) == expected
    assert "[x]" not in screen[0]
    assert screen[-1] == "\x1b[?25h"  # the cursor is always shown again


def test_posix_key_codes():
    chunks = iter([b"\x1b[B", b" \x1b[A", b"\x1bOB\r", b"\x1b", b""])
    keys = list(picker._posix_keys(lambda: next(chunks)))
    assert keys == ["down", "toggle", "up", "down", "enter", "cancel"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows console")
def test_windows_key_codes(monkeypatch):
    codes = iter("\xe0P \xe0H\x00;\r\x1b\x03")
    monkeypatch.setattr("msvcrt.getwch", lambda: next(codes))
    keys = picker._windows_keys()
    got = [next(keys) for _ in range(7)]
    assert got == ["down", "toggle", "up", "other", "enter", "cancel", "cancel"]


@pytest.mark.parametrize(
    ("answers", "expected"), [(["1, 3"], [0, 2]), (["9", "x", "2 2,"], [1]), ([""], None)]
)
def test_numbered_list(answers, expected):
    it = iter(answers)
    got = picker._pick_by_number("Which?", OPTIONS, lambda _: next(it), lambda _: None)
    assert got == expected


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
def test_in_a_real_terminal():
    import pty
    import subprocess

    code = "from envvalet.picker import pick; print('GOT', pick('Which?', ['one', 'two']))"
    ours, theirs = pty.openpty()
    env = {**os.environ, "TERM": "xterm"}
    p = subprocess.Popen(
        [sys.executable, "-c", code], stdin=theirs, stdout=theirs, stderr=theirs, env=env
    )
    try:
        out = b""
        while b"[ ] two" not in out:
            out += os.read(ours, 1024)
        os.write(ours, b"\x1b[B \r")
        while b"GOT [1]" not in out:
            out += os.read(ours, 1024)
        assert b"> [x] two" in out
        assert p.wait(timeout=20) == 0
    finally:
        p.kill()
        os.close(ours)
        os.close(theirs)


# --- envvalet install --------------------------------------------------------------------


def run_install(tmp_path, choose=None, action="install", yes=False):
    for folder in (".cursor", ".codex"):
        (tmp_path / folder).mkdir(exist_ok=True)
    env, _ = make_env(tmp_path)
    lines = []
    code = run_command(action, None, yes, False, None, env=env, out=lines.append, choose=choose)
    return code, "\n".join(lines)


def test_install_only_touches_the_picked_agents(tmp_path):
    shown = []

    def choose(title, options):
        shown.append([o.split()[0] for o in options])
        return [1]

    code, out = run_install(tmp_path, choose)
    assert code == 0, out
    assert shown == [["Cursor", "Codex"]]
    assert "envvalet" in (tmp_path / ".codex" / "config.toml").read_text()
    assert not (tmp_path / ".cursor" / "mcp.json").exists()

    assert run_install(tmp_path, choose, action="uninstall")[0] == 0
    assert "envvalet" not in (tmp_path / ".codex" / "config.toml").read_text()


@pytest.mark.parametrize("picked", [[], None])
def test_install_with_nothing_picked_changes_nothing(tmp_path, picked):
    code, out = run_install(tmp_path, lambda *_: picked)
    assert code == 1 and "nothing changed" in out
    assert not list(tmp_path.glob(".*/*"))


def test_install_without_a_terminal_asks_for_flags(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO())
    code, out = run_install(tmp_path)
    assert code == 2 and "--agent (cursor, codex)" in out
    assert not list(tmp_path.glob(".*/*"))


def test_yes_uses_every_agent_found(tmp_path):
    assert run_install(tmp_path, lambda *_: pytest.fail("asked"), yes=True)[0] == 0
    assert len(list(tmp_path.glob(".*/*"))) == 2
