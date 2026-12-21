"""A checkbox list for the terminal: arrow keys move, space selects, Enter confirms.

Standard library only. Terminals without key-by-key input or cursor movement get a numbered
list instead.
"""

import os
import re
import shutil
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager

HELP = "Up/Down move, Space select, A all/none, Enter confirm, Esc cancel"
_KEYS = {
    "\x1b[A": "up",
    "\x1bOA": "up",
    "k": "up",
    "\x1b[B": "down",
    "\x1bOB": "down",
    "j": "down",
    " ": "toggle",
    "a": "all",
    "A": "all",
    "\r": "enter",
    "\n": "enter",
    "\x1b": "cancel",
    "q": "cancel",
    "\x03": "cancel",
    "\x04": "cancel",
}
_WINDOWS_ARROWS = {"H": "up", "P": "down"}
_KEY_RE = re.compile(r"\x1b[\[O][0-9;]*[A-Za-z~]|.", re.S)


def pick(title: str, options: list[str]) -> list[int] | None:
    """The chosen positions in options; nothing is selected at first. None if cancelled."""
    try:
        with _raw_keys() as keys:
            return _pick_with_keys(title, options, keys, _write)
    except _NoRawKeys:
        return _pick_by_number(title, options)
    except KeyboardInterrupt:
        return None


def _write(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _pick_with_keys(
    title: str, options: list[str], keys: Iterator[str], write: Callable[[str], None]
) -> list[int] | None:
    chosen: set[int] = set()
    cursor = 0
    # A line that wraps would break redrawing, so cut lines to the terminal's width.
    width = max(shutil.get_terminal_size().columns - 1, 20)

    def draw() -> str:
        lines = [
            f"{'>' if i == cursor else ' '} [{'x' if i in chosen else ' '}] {option}"[:width]
            for i, option in enumerate(options)
        ]
        return "".join(f"\x1b[2K{line}\n" for line in lines)

    write(f"{title}\n{HELP[:width]}\n\x1b[?25l{draw()}")
    try:
        for key in keys:
            if key == "enter":
                return sorted(chosen)
            if key == "cancel":
                return None
            if key == "up":
                cursor = (cursor - 1) % len(options)
            elif key == "down":
                cursor = (cursor + 1) % len(options)
            elif key == "toggle":
                chosen ^= {cursor}
            elif key == "all":
                chosen = set() if len(chosen) == len(options) else set(range(len(options)))
            else:
                continue
            write(f"\x1b[{len(options)}A{draw()}")
        return None
    finally:
        write("\x1b[?25h")


def _pick_by_number(
    title: str,
    options: list[str],
    ask: Callable[[str], str] = input,
    write: Callable[[str], None] = _write,
) -> list[int] | None:
    write(title + "\n" + "".join(f"  {i}. {o}\n" for i, o in enumerate(options, 1)))
    while True:
        try:
            answer = ask("Numbers, separated by commas (empty to cancel): ")
        except EOFError:
            return None
        parts = re.split(r"[\s,]+", answer.strip(" ,"))
        if parts == [""]:
            return None
        if all(p.isdecimal() and 1 <= int(p) <= len(options) for p in parts):
            return sorted({int(p) - 1 for p in parts})
        write(f"Please type numbers from 1 to {len(options)}.\n")


# --- reading single keys -----------------------------------------------------------------


class _NoRawKeys(Exception):
    """This terminal can't give single key presses or redraw lines."""


@contextmanager
def _raw_keys() -> Iterator[Iterator[str]]:
    if not sys.stdout.isatty() or os.environ.get("TERM") == "dumb":
        raise _NoRawKeys
    if sys.platform == "win32":
        if not _enable_windows_escapes():
            raise _NoRawKeys
        yield _windows_keys()
        return
    import termios
    import tty

    fd = sys.stdin.fileno()
    try:
        old = termios.tcgetattr(fd)
    except termios.error:
        raise _NoRawKeys from None
    try:
        tty.setcbreak(fd)
        yield _posix_keys(lambda: os.read(fd, 64))
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _posix_keys(read: Callable[[], bytes]) -> Iterator[str]:
    while data := read().decode("utf-8", "replace"):
        for m in _KEY_RE.finditer(data):
            yield _KEYS.get(m[0], "other")


def _windows_keys() -> Iterator[str]:
    import msvcrt

    while True:
        c = msvcrt.getwch()
        if c in ("\x00", "\xe0"):  # an arrow or function key: its code follows
            yield _WINDOWS_ARROWS.get(msvcrt.getwch(), "other")
        else:
            yield _KEYS.get(c, "other")


def _enable_windows_escapes() -> bool:
    """Turn on cursor-movement codes, which older Windows consoles leave off."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetStdHandle.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel32.GetStdHandle(-11))  # standard output
    mode = ctypes.c_ulong()
    if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        return False
    return bool(kernel32.SetConsoleMode(handle, mode.value | 4))
