"""The MCP server.

Every tool returns masked data or an error message; none returns a secret value.
Write tools are added in milestone 4 (see SPEC.md).
"""

import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from keyhush import __version__
from keyhush.files import FileKind, UnsupportedFileError, classify, read_text, resolve
from keyhush.fingerprint import Fingerprinter
from keyhush.masker import MaskResult, mask
from keyhush.parser import parse

INSTRUCTIONS = """\
keyhush gives safe access to files that hold secrets: .env files and shell rc files \
such as .zshrc and .bashrc.

- Never read these files directly, with a file-read tool or with shell commands such as \
cat, grep, head, type or Get-Content. Use keyhush's tools: every secret value comes back masked.
- Never ask the user to paste a secret into the chat. To get a secret into a file, add the \
key and call request_secret, which gives the command the user types themselves.
- A masked value looks like <masked fp:3fa9c2>. Equal fingerprints mean equal values. \
Never write a masked value back into a file.
"""

FilePath = Annotated[
    str, Field(description="Path to the file. Use an absolute path; '~' is expanded.")
]
_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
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
    server = MCPServer(name="keyhush", version=__version__, instructions=INSTRUCTIONS)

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
            f"# keyhush: {p} ({_KIND_LABEL[kind]}). {result.masked_count} value(s) masked. "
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
