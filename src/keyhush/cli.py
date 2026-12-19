"""Command line entry point.

`keyhush` with no command runs the MCP server on stdio, which is what agents launch.
Nothing but MCP protocol messages may be written to stdout in that mode.
"""

import argparse

from keyhush import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keyhush",
        description="MCP server that masks secrets in .env files and dotfiles for AI agents.",
    )
    parser.add_argument("--version", action="version", version=f"keyhush {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the MCP server on stdio (the default)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in (None, "serve"):
        from keyhush.server import run

        run()
    return 0
