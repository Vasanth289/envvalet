"""Command line entry point.

`envvalet` with no command runs the MCP server on stdio, which is what agents launch.
Nothing but MCP protocol messages may be written to stdout in that mode.

`envvalet set` is for the user, in their own terminal: it reads a secret with hidden input
and writes it to the file, so the value never passes through an agent.
"""

import argparse
import getpass
import sys

from envvalet import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="envvalet",
        description="MCP server that masks secrets in .env files and dotfiles for AI agents.",
    )
    parser.add_argument("--version", action="version", version=f"envvalet {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the MCP server on stdio (the default)")
    s = sub.add_parser(
        "set",
        help="type a secret value into a file, with hidden input",
        description="Set KEY's value in FILE. The value is read with hidden input (or from "
        "stdin with --stdin) and never printed.",
    )
    s.add_argument("key", metavar="KEY")
    s.add_argument("--file", required=True, metavar="FILE", help="the .env or shell rc file")
    s.add_argument(
        "--stdin",
        action="store_true",
        help="read the value from stdin, e.g. `op read op://vault/item/field | envvalet set ...`",
    )
    for action, text in (
        ("install", "register envvalet with the AI agents on this machine"),
        ("uninstall", "remove envvalet from the AI agents on this machine"),
    ):
        from envvalet.installer import AGENT_IDS

        p = sub.add_parser(action, help=text, description=text[0].upper() + text[1:] + ".")
        p.add_argument(
            "--agent",
            action="append",
            choices=AGENT_IDS,
            help="this agent (repeatable); default: choose from a list of the agents found",
        )
        p.add_argument(
            "-y",
            "--yes",
            action="store_true",
            help="don't ask; without --agent, use every agent found",
        )
        p.add_argument("--dry-run", action="store_true", help="show what would change")
        if action == "install":
            p.add_argument(
                "--from-source",
                metavar="DIR",
                help="run envvalet from a local source folder (for development)",
            )
    return parser


def _read_value(key: str, from_stdin: bool) -> str:
    if from_stdin:
        value = sys.stdin.read()
        if value.endswith("\r\n"):
            return value[:-2]
        return value[:-1] if value.endswith("\n") else value
    if not sys.stdin.isatty():
        raise SystemExit("envvalet: no terminal to prompt in; pipe the value in with --stdin.")
    return getpass.getpass(f"Value for {key} (input hidden): ")


def cmd_set(key: str, file: str, from_stdin: bool) -> int:
    from envvalet import editor
    from envvalet.files import UnsupportedFileError, classify, read_document, resolve, write_atomic
    from envvalet.fingerprint import Fingerprinter

    path = resolve(file)
    try:
        kind = classify(path)
        editor.check_key(key)
        text, bom = read_document(path) if path.exists() else ("", False)
        editor.check_replaceable(text, key, kind)  # before asking for the value
    except (UnsupportedFileError, editor.EditError, ValueError) as exc:
        print(f"envvalet: {exc}", file=sys.stderr)
        return 2
    if not path.parent.is_dir():
        print(f"envvalet: no such folder: {path.parent}", file=sys.stderr)
        return 2

    try:
        value = _read_value(key, from_stdin)
    except KeyboardInterrupt:
        print("\nenvvalet: cancelled, nothing written.", file=sys.stderr)
        return 130
    if not value:
        print("envvalet: empty value, nothing written.", file=sys.stderr)
        return 1

    # "Replaced" only when there was a value to replace; filling an empty key is "Set".
    existed = any(a.value for a in editor.active(text, key))
    try:
        write_atomic(path, editor.set_value(text, key, value, kind, secret=True), bom)
    except OSError as exc:
        print(f"envvalet: couldn't write {path}: {exc}", file=sys.stderr)
        return 1
    verb = "Replaced" if existed else "Set"
    print(f"{verb} {key} in {path} (fingerprint {Fingerprinter()(value)}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "set":
        return cmd_set(args.key, args.file, args.stdin)
    if args.command in ("install", "uninstall"):
        from envvalet.installer import run_command

        return run_command(
            args.command, args.agent, args.yes, args.dry_run, getattr(args, "from_source", None)
        )
    from envvalet.server import run

    run()
    return 0
