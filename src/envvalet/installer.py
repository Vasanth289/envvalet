"""`envvalet install` / `envvalet uninstall`: register envvalet with the agents on this machine.

Each agent keeps its MCP servers in its own config file and format. Other entries in those
files are always kept. A file envvalet can't parse safely (e.g. JSON with comments) is left
untouched and the user gets the entry to add by hand.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from envvalet.files import write_atomic
from envvalet.picker import pick

NAME = "envvalet"


class InstallError(Exception):
    pass


@dataclass
class Env:
    """Everything platform-specific, so tests can fake it."""

    home: Path
    platform: str = sys.platform
    environ: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    which: Callable[[str], str | None] = shutil.which
    run: Callable[[list[str]], subprocess.CompletedProcess] = lambda cmd: subprocess.run(  # noqa: S603
        cmd, capture_output=True, text=True, timeout=60
    )

    @property
    def appdata(self) -> Path:
        return Path(self.environ.get("APPDATA") or self.home / "AppData" / "Roaming")

    def app_support(self, name: str) -> Path | None:
        """Per-user app config folder: %APPDATA%\\name, ~/Library/Application Support/name,
        or $XDG_CONFIG_HOME/name."""
        if self.platform == "win32":
            return self.appdata / name
        if self.platform == "darwin":
            return self.home / "Library" / "Application Support" / name
        xdg = self.environ.get("XDG_CONFIG_HOME")
        return (Path(xdg) if xdg else self.home / ".config") / name


@dataclass
class Launch:
    """How agents start envvalet."""

    command: str
    args: list[str]

    @classmethod
    def default(cls, env: Env, source: Path | None = None) -> "Launch":
        # An absolute path: GUI apps (notably on macOS) don't inherit the shell's PATH.
        uvx = env.which("uvx") or "uvx"
        if source:
            return cls(uvx, ["--from", str(source), NAME])
        return cls(uvx, [NAME])

    def as_text(self) -> str:
        return " ".join([self.command, *self.args])


# --- config file helpers ---------------------------------------------------------------


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise InstallError(f"{path} isn't plain JSON (it may contain comments)") from None
    if not isinstance(data, dict):
        raise InstallError(f"{path} doesn't hold a JSON object")
    return data


def _json_set(path: Path, top_key: str, entry: dict | None) -> str:
    """Set (or with entry=None remove) servers[NAME] under top_key. Returns what happened."""
    data = _load_json(path)
    servers = data.get(top_key)
    if servers is None:
        servers = data[top_key] = {}
    if not isinstance(servers, dict):
        raise InstallError(f"'{top_key}' in {path} isn't a JSON object")
    if entry is None:
        if NAME not in servers:
            return "not installed"
        del servers[NAME]
        status = "removed"
    else:
        if servers.get(NAME) == entry:
            return "already installed"
        status = "updated" if NAME in servers else "added"
        servers[NAME] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return status


_TOML_HEADER = re.compile(rf"^\[mcp_servers\.{NAME}\][ \t]*$", re.M)
_TOML_NEXT_TABLE = re.compile(r"^\[", re.M)


def _toml_set(path: Path, launch: Launch | None) -> str:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    try:
        current = tomllib.loads(text).get("mcp_servers", {}).get(NAME)
    except tomllib.TOMLDecodeError:
        raise InstallError(f"{path} isn't valid TOML") from None
    want = None if launch is None else {"command": launch.command, "args": launch.args}
    if current == want:
        return "already installed" if want else "not installed"
    # Remove the existing [mcp_servers.envvalet] table, if any.
    m = _TOML_HEADER.search(text)
    if m:
        nxt = _TOML_NEXT_TABLE.search(text, m.end())
        text = text[: m.start()] + (text[nxt.start() :] if nxt else "")
    elif current is not None:
        raise InstallError(f"{path} defines {NAME} in a form envvalet can't edit")
    if want:
        # JSON string escapes are valid TOML basic strings.
        block = (
            f"[mcp_servers.{NAME}]\n"
            f"command = {json.dumps(launch.command)}\n"
            f"args = [{', '.join(json.dumps(a) for a in launch.args)}]\n"
        )
        text = text.rstrip("\n") + ("\n\n" if text.strip() else "") + block
    if tomllib.loads(text).get("mcp_servers", {}).get(NAME) != want:
        raise InstallError(f"couldn't update {path} safely")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, text)
    return ("updated" if current else "added") if want else "removed"


# --- agents ----------------------------------------------------------------------------


@dataclass
class Agent:
    id: str
    name: str
    detect: Callable[[Env], bool]
    config: Callable[[Env], Path | None]
    apply: Callable[[Env, Launch | None], str]  # Launch None = uninstall
    manual: Callable[[Launch], str]  # what to add by hand if apply fails


def _stdio_json(launch: Launch, typed: bool) -> dict:
    entry = {"type": "stdio"} if typed else {}
    entry.update({"command": launch.command, "args": launch.args})
    return entry


def _manual_json(top_key: str, launch: Launch, typed: bool) -> str:
    return json.dumps({top_key: {NAME: _stdio_json(launch, typed)}}, indent=2)


# Claude Code: prefer its CLI, since a running Claude Code may rewrite ~/.claude.json.
def _claude_code_apply(env: Env, launch: Launch | None) -> str:
    claude = env.which("claude")
    if claude:
        env.run([claude, "mcp", "remove", "-s", "user", NAME])
        if launch is None:
            return "removed (claude CLI)"
        r = env.run([claude, "mcp", "add", "-s", "user", NAME, "--", launch.command, *launch.args])
        if r.returncode != 0:
            raise InstallError(f"`claude mcp add` failed: {(r.stderr or r.stdout).strip()}")
        return "added (claude CLI)"
    status = _json_set(
        env.home / ".claude.json", "mcpServers", launch and _stdio_json(launch, True)
    )
    return status + " (restart Claude Code; a running session may undo edits to this file)"


def _copilot_config(env: Env) -> Path:
    base = env.environ.get("COPILOT_HOME")
    return (Path(base) if base else env.home / ".copilot") / "mcp-config.json"


def _codex_config(env: Env) -> Path:
    base = env.environ.get("CODEX_HOME")
    return (Path(base) if base else env.home / ".codex") / "config.toml"


def _claude_desktop_config(env: Env) -> Path | None:
    if env.platform not in ("win32", "darwin"):
        return None  # no official Claude Desktop for Linux
    return env.app_support("Claude") / "claude_desktop_config.json"


def _json_agent_apply(
    config: Callable[[Env], Path | None], typed: bool
) -> Callable[[Env, Launch | None], str]:
    def apply(env: Env, launch: Launch | None) -> str:
        path = config(env)
        if path is None:
            raise InstallError("not available on this platform")
        return _json_set(path, "mcpServers", launch and _stdio_json(launch, typed))

    return apply


AGENTS: list[Agent] = [
    Agent(
        "claude-code",
        "Claude Code",
        detect=lambda e: (
            bool(e.which("claude"))
            or (e.home / ".claude.json").exists()
            or (e.home / ".claude").is_dir()
        ),
        config=lambda e: e.home / ".claude.json",
        apply=_claude_code_apply,
        manual=lambda launch: f"claude mcp add -s user {NAME} -- {launch.as_text()}",
    ),
    Agent(
        "claude-desktop",
        "Claude Desktop",
        detect=lambda e: (c := _claude_desktop_config(e)) is not None and c.parent.is_dir(),
        config=_claude_desktop_config,
        apply=_json_agent_apply(_claude_desktop_config, typed=False),
        manual=lambda launch: _manual_json("mcpServers", launch, typed=False),
    ),
    Agent(
        # Format as widely documented (~/.cursor/mcp.json, "mcpServers"); Cursor's own docs
        # couldn't be checked when this was written.
        "cursor",
        "Cursor",
        detect=lambda e: bool(e.which("cursor")) or (e.home / ".cursor").is_dir(),
        config=lambda e: e.home / ".cursor" / "mcp.json",
        apply=_json_agent_apply(lambda e: e.home / ".cursor" / "mcp.json", typed=False),
        manual=lambda launch: _manual_json("mcpServers", launch, typed=False),
    ),
    Agent(
        # VS Code's recommended place for new servers: the Copilot config, shared with
        # Copilot CLI (the editor-managed mcp.json is being retired).
        "vscode",
        "VS Code (Copilot)",
        detect=lambda e: (
            bool(e.which("code") or e.which("copilot"))
            or _copilot_config(e).parent.is_dir()
            or (e.app_support("Code") / "User").is_dir()
        ),
        config=_copilot_config,
        apply=_json_agent_apply(_copilot_config, typed=True),
        manual=lambda launch: _manual_json("mcpServers", launch, typed=True),
    ),
    Agent(
        "codex",
        "Codex",
        detect=lambda e: bool(e.which("codex")) or _codex_config(e).parent.is_dir(),
        config=_codex_config,
        apply=lambda e, launch: _toml_set(_codex_config(e), launch),
        manual=lambda launch: (
            f"[mcp_servers.{NAME}]\ncommand = {json.dumps(launch.command)}\n"
            f"args = [{', '.join(json.dumps(a) for a in launch.args)}]"
        ),
    ),
]
AGENT_IDS = [a.id for a in AGENTS]


def select(env: Env, ids: list[str] | None) -> list[Agent]:
    if ids:
        return [a for a in AGENTS if a.id in ids]
    return [a for a in AGENTS if a.detect(env)]


# --- command ---------------------------------------------------------------------------


def run_command(
    action: str,
    ids: list[str] | None,
    yes: bool,
    dry_run: bool,
    source: str | None,
    env: Env | None = None,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
    choose: Callable[[str, list[str]], list[int] | None] | None = None,
) -> int:
    """choose shows the agents and returns the picked positions; by default a checkbox list
    in the terminal."""
    if choose is None and sys.stdin.isatty():
        choose = pick
    env = env or Env(home=Path.home())
    agents = select(env, ids)
    if not agents:
        out(
            f"envvalet: no supported agents found. Pick some with --agent ({', '.join(AGENT_IDS)})."
        )
        return 1
    launch = Launch.default(env, Path(source).expanduser().resolve() if source else None)
    installing = action == "install"
    if installing and not env.which("uvx"):
        out("Warning: uvx isn't on PATH. Install uv first: https://docs.astral.sh/uv/")

    verb = "Register envvalet with" if installing else "Remove envvalet from"
    # Never act on every agent found unless the user asks for that with --yes.
    if not ids and not yes and not dry_run:
        if choose is None:
            out(
                "envvalet: no terminal to choose in. Name the agents with --agent "
                f"({', '.join(a.id for a in agents)}) and add --yes, or use --yes for all of them."
            )
            return 2
        picked = choose(
            f"{verb} which agents?", [f"{a.name:<18} {a.config(env) or ''}" for a in agents]
        )
        if not picked:
            out("Nothing selected, nothing changed.")
            return 1
        agents = [agents[i] for i in picked]
        yes = True  # picking them was the confirmation

    out(f"{verb}:")
    for a in agents:
        cfg = a.config(env)
        out(f"  - {a.name:<18} {cfg if cfg else '(not available on this platform)'}")
    if installing:
        out(f"Agents will start it with: {launch.as_text()}")
    if dry_run:
        return 0
    if not yes:
        if not sys.stdin.isatty():
            out("envvalet: no terminal to confirm in; pass --yes.")
            return 2
        if ask("Continue? [y/N] ").strip().lower() not in ("y", "yes"):
            out("Nothing changed.")
            return 1

    failed = 0
    for a in agents:
        try:
            status = a.apply(env, launch if installing else None)
            out(f"  {a.name:<18} {status}")
        except (InstallError, OSError) as exc:
            failed += 1
            out(f"  {a.name:<18} FAILED: {exc}")
            if installing:
                if isinstance(exc, PermissionError):
                    out(f"    Once that's fixed, run: uvx {NAME} install --agent {a.id}")
                    out("    Or add this by hand, if you can edit the file:")
                else:
                    out("    Add this by hand instead:")
                out("\n".join("      " + line for line in a.manual(launch).splitlines()))
    if installing and failed < len(agents):
        out("Restart the agents (or reload their MCP servers) to pick up the change.")
    return 1 if failed else 0
