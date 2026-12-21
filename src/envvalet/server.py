"""The MCP server.

Every tool returns masked data or an error message; none returns a secret value.
Write tools are added in milestone 4 (see SPEC.md).
"""

import importlib.metadata
import inspect
import os
import re
import shlex
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from envvalet import __version__, editor
from envvalet.editor import EditError
from envvalet.files import (
    FileKind,
    UnsupportedFileError,
    classify,
    read_document,
    read_text,
    resolve,
    write_atomic,
)
from envvalet.fingerprint import Fingerprinter
from envvalet.masker import MaskResult, mask
from envvalet.parser import parse

INSTRUCTIONS = """\
envvalet gives safe access to files that hold secrets: .env files and shell rc files \
such as .zshrc and .bashrc.

- Never read these files directly, with a file-read tool or with shell commands such as \
cat, grep, head, type or Get-Content. Use envvalet's tools: every secret value comes back masked.
- Never ask the user to paste a secret into the chat. To get a secret into a file, add the \
key and call request_secret, which gives the command the user types themselves.
- A masked value looks like <masked fp:3fa9c2>. Equal fingerprints mean equal values. \
Never write a masked value back into a file.
"""

FilePath = Annotated[
    str, Field(description="Path to the file. Use an absolute path; '~' is expanded.")
]
_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
_DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)
Key = Annotated[str, Field(description="The key (variable) name, e.g. OPENAI_API_KEY.")]
_KIND_LABEL = {
    FileKind.SECRETS: "secrets file: every value is masked except PORT, HOST, DEBUG, "
    "LOG_LEVEL, NODE_ENV, ENVIRONMENT and TZ",
    FileKind.SHELL_RC: "shell rc file: values that look secret are masked",
}


def _load(path: str, fp: Fingerprinter) -> tuple[Path, FileKind, MaskResult]:
    p = resolve(path)
    try:
        kind = classify(p)
        text = read_text(p)
    except (UnsupportedFileError, FileNotFoundError, ValueError) as exc:
        raise ToolError(str(exc)) from None
    return p, kind, mask(parse(text), kind, fp)


def _open_for_edit(path: str, create: bool = False) -> tuple[Path, FileKind, str, bool]:
    """(path, kind, text, has_bom); a missing file is empty when create is True."""
    p = resolve(path)
    try:
        kind = classify(p)
        if create and not p.exists():
            if not p.parent.is_dir():
                raise FileNotFoundError(f"No such folder: {p.parent}")
            return p, kind, "", False
        text, bom = read_document(p)
    except (UnsupportedFileError, FileNotFoundError, ValueError) as exc:
        raise ToolError(str(exc)) from None
    return p, kind, text, bom


def _write(p: Path, text: str, bom: bool = False) -> None:
    try:
        write_atomic(p, text, bom)
    except OSError as exc:
        raise ToolError(f"Couldn't write {p}: {exc}") from None


def _save(p: Path, kind: FileKind, old: str, new: str, bom: bool) -> None:
    try:
        editor.guard(old, new, kind)
    except EditError as exc:
        raise ToolError(str(exc)) from None
    _write(p, new, bom)


def _quote_arg(arg: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_./:\\=@%+-]+", arg):
        return arg
    return f'"{arg}"' if os.name == "nt" else shlex.quote(arg)


def _installed_from_index() -> bool:
    """True when envvalet came from PyPI, not from a local folder (which records a URL)."""
    try:
        return importlib.metadata.distribution("envvalet").read_text("direct_url.json") is None
    except importlib.metadata.PackageNotFoundError:
        return False


def set_command(key: str, p: Path) -> str:
    """The command the user types to set a secret, for the envvalet this server runs."""
    installed = shutil.which("envvalet")
    own_env = Path(sys.prefix).resolve()
    if installed and own_env not in Path(installed).resolve().parents:
        parts = ["envvalet"]  # installed separately and on PATH
    elif _installed_from_index():
        parts = ["uvx", "envvalet"]  # the usual setup: agents run `uvx envvalet`
    else:  # running from local source (development): call this exact interpreter
        parts = [sys.executable, "-m", "envvalet"]
    cmd = " ".join(_quote_arg(a) for a in [*parts, "set", key, "--file", str(p)])
    if os.name == "nt" and cmd.startswith('"'):
        cmd = "& " + cmd  # PowerShell needs & to run a quoted program path
    return cmd


def _key_row(k) -> dict:
    row = {"key": k.key, "line": k.line, "status": k.status}
    if k.type:
        row["type"] = k.type
    if k.fingerprint:
        row["fingerprint"] = k.fingerprint
    if k.commented:
        row["commented_out"] = True
    return row


def create_server(fp: Fingerprinter | None = None) -> MCPServer:
    fp = fp or Fingerprinter()
    server = MCPServer(name="envvalet", version=__version__, instructions=INSTRUCTIONS)

    def read_tool(fn: Callable) -> Callable:
        return server.tool(annotations=_READ_ONLY, description=inspect.cleandoc(fn.__doc__))(fn)

    @read_tool
    def read_file(path: FilePath) -> str:
        """Read a .env file or shell rc file (.zshrc, .bashrc, ...) with every secret value
        masked. Use this instead of reading such files directly or with shell commands.

        Comments, order, blank lines and non-secret values are kept. A masked value looks
        like <masked:openai-key fp:3fa9c2>: the detected type (when known) and a fingerprint;
        equal fingerprints mean equal values. An empty value is shown as empty (KEY=).
        """
        p, kind, result = _load(path, fp)
        header = (
            f"# envvalet: {p} ({_KIND_LABEL[kind]}). {result.masked_count} value(s) masked. "
            "Masked values can't be revealed.\n"
        )
        return header + result.text

    @read_tool
    def list_keys(path: FilePath) -> dict:
        """List the keys in a .env file or shell rc file without their values.

        For each key: line number; status 'masked' (set, value hidden), 'empty' (no value)
        or 'clear' (not secret, readable with read_file); detected token type; fingerprint
        (equal fingerprints mean equal values); and whether it is commented out.
        """
        p, _kind, result = _load(path, fp)
        return {"file": str(p), "keys": [_key_row(k) for k in result.keys]}

    @read_tool
    def compare_files(path_a: FilePath, path_b: FilePath) -> dict:
        """Compare the keys of two .env or shell rc files without revealing values, e.g.
        .env against .env.example (missing keys) or .env against .env.prod (which values
        differ). Commented-out keys are ignored.
        """
        a = _active(_load(path_a, fp)[2])
        b = _active(_load(path_b, fp)[2])
        both = [k for k in a if k in b]
        return {
            "only_in_a": [k for k in a if k not in b],
            "only_in_b": [k for k in b if k not in a],
            "same_value": [k for k in both if a[k] == b[k]],
            "different_value": [
                {"key": k, "a": a[k][0], "b": b[k][0]} for k in both if a[k] != b[k]
            ],
        }

    def tool(annotations: ToolAnnotations) -> Callable[[Callable], Callable]:
        def register(fn: Callable) -> Callable:
            return server.tool(annotations=annotations, description=inspect.cleandoc(fn.__doc__))(
                fn
            )

        return register

    def edit(fn: Callable[[], str]) -> str:
        try:
            return fn()
        except EditError as exc:
            raise ToolError(str(exc)) from None

    @tool(_WRITE)
    def add_key(
        path: FilePath,
        key: Key,
        comment: Annotated[
            str | None, Field(description="Optional one-line comment written above the key.")
        ] = None,
        after_key: Annotated[
            str | None, Field(description="Insert after this key; default is the end.")
        ] = None,
    ) -> str:
        """Add a key with an empty value to a .env or shell rc file (creating the file if
        needed). Secret values are never set through envvalet: after adding a key that needs
        one, call request_secret and give the user the command it returns.
        """
        p, kind, text, bom = _open_for_edit(path, create=True)
        new = edit(lambda: editor.add_key(text, key, kind, comment, after_key))
        _save(p, kind, text, new, bom)
        return f"Added {key} with an empty value to {p}."

    @tool(_DESTRUCTIVE)
    def remove_key(path: FilePath, key: Key) -> str:
        """Remove a key and its value from a .env or shell rc file. Commented-out copies of
        the key are left alone.
        """
        p, kind, text, bom = _open_for_edit(path)
        new, n = edit(lambda: editor.remove_key(text, key, kind))
        _save(p, kind, text, new, bom)
        return f"Removed {key} from {p}" + (f" ({n} occurrences)." if n > 1 else ".")

    @tool(_WRITE)
    def rename_key(
        path: FilePath,
        old_key: Annotated[str, Field(description="The current key name.")],
        new_key: Annotated[str, Field(description="The new key name.")],
    ) -> str:
        """Rename a key in a .env or shell rc file. Its value is kept unchanged."""
        p, kind, text, bom = _open_for_edit(path)
        new = edit(lambda: editor.rename_key(text, old_key, new_key))
        _save(p, kind, text, new, bom)
        return f"Renamed {old_key} to {new_key} in {p}."

    @tool(_WRITE)
    def set_value(
        path: FilePath,
        key: Key,
        value: Annotated[str, Field(description="The new value, unquoted.")],
    ) -> str:
        """Set the value of a key that isn't secret, adding the key if missing. In .env files
        only PORT, HOST, DEBUG, LOG_LEVEL, NODE_ENV, ENVIRONMENT and TZ can be set; in shell rc
        files, any key whose name and value don't look secret. For secrets, call
        request_secret instead. envvalet adds quotes where needed.
        """
        p, kind, text, bom = _open_for_edit(path, create=True)
        new = edit(lambda: editor.set_value(text, key, value, kind))
        _save(p, kind, text, new, bom)
        return f"Set {key} in {p}."

    @tool(_WRITE)
    def edit_file(
        path: FilePath,
        old_text: Annotated[
            str, Field(description="Exact text to replace, copied from read_file's output.")
        ],
        new_text: Annotated[str, Field(description="The replacement text.")],
    ) -> str:
        """Replace text in a .env or shell rc file, like a find-and-replace on what read_file
        shows. Use it for changes the key tools don't cover: comments, PATH, aliases,
        non-secret values. old_text must appear exactly once in read_file's output (leave out
        its '# envvalet:' header line) and must not overlap a masked value. new_text can't
        contain a masked value or a new secret; for secrets use request_secret.
        """
        p, kind, text, bom = _open_for_edit(path)
        new = edit(lambda: editor.edit_view(text, old_text, new_text, kind, fp))
        _save(p, kind, text, new, bom)
        return f"Edited {p}."

    @tool(_WRITE)
    def write_example(
        path: FilePath,
        output: Annotated[
            str | None,
            Field(description="Where to write it; default is .env.example next to the file."),
        ] = None,
        overwrite: Annotated[
            bool, Field(description="Replace the output file if it exists.")
        ] = False,
    ) -> str:
        """Write a .env.example from a .env file: same keys, comments and order, every value
        empty. Comments that contain a secret, and lines that aren't assignments, are left out.
        """
        p, kind, text, _bom = _open_for_edit(path)
        if kind is not FileKind.SECRETS:
            raise ToolError("write_example works on .env files only.")
        out = resolve(output) if output else p.with_name(".env.example")
        try:
            if classify(out) is not FileKind.SECRETS:
                raise UnsupportedFileError("")
        except UnsupportedFileError:
            raise ToolError(f"The output must be a .env-style file, not '{out.name}'.") from None
        if out == p:
            raise ToolError("The output can't be the file itself.")
        if out.exists() and not overwrite:
            raise ToolError(f"{out} already exists. Pass overwrite=true to replace it.")
        _write(out, editor.make_example(text, kind))
        return f"Wrote {out}."

    @tool(_READ_ONLY)
    def request_secret(path: FilePath, key: Key) -> str:
        """Get the command the user runs in their own terminal to type a secret value into a
        file. Changes nothing. Show the command to the user; the value is typed with hidden
        input and never passes through the chat. Afterwards, list_keys shows the key as
        'masked'. Never ask the user to paste a secret into the chat instead.
        """
        p = resolve(path)
        try:
            classify(p)
            editor.check_key(key)
        except (UnsupportedFileError, EditError) as exc:
            raise ToolError(str(exc)) from None
        return (
            "Ask the user to run this in their own terminal (not through you). It asks for "
            f"the value with hidden input and writes it to the file:\n\n    {set_command(key, p)}"
        )

    return server


def _active(result: MaskResult) -> dict[str, tuple[str, str | None]]:
    """key -> (status, comparable value token) for keys that aren't commented out."""
    out: dict[str, tuple[str, str | None]] = {}
    for k in result.keys:
        if not k.commented:
            out[k.key] = (k.status, k.fingerprint)
    return out


def run() -> None:
    create_server().run("stdio")
