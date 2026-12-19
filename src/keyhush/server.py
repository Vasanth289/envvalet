"""The MCP server. Tools are added in milestones 3 and 4 (see SPEC.md)."""

from mcp.server.mcpserver import MCPServer

from keyhush import __version__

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


def create_server() -> MCPServer:
    return MCPServer(name="keyhush", version=__version__, instructions=INSTRUCTIONS)


def run() -> None:
    create_server().run("stdio")
