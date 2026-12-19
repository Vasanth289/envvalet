import json
import subprocess
import tomllib

import pytest

from envvalet.installer import Env, Launch, run_command

UVX = "/opt/uv/uvx"


def make_env(tmp_path, platform="linux", tools=("uvx",), environ=None):
    calls = []

    def which(name):
        return (
            f"/opt/bin/{name}"
            if name in tools and name != "uvx"
            else (UVX if name == "uvx" and "uvx" in tools else None)
        )

    def run(cmd):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    env = Env(home=tmp_path, platform=platform, environ=environ or {}, which=which, run=run)
    return env, calls


def install(env, *ids, action="install", source=None):
    lines = []
    code = run_command(
        action, list(ids) or None, yes=True, dry_run=False, source=source, env=env, out=lines.append
    )
    return code, "\n".join(lines)


ENTRY = {"command": UVX, "args": ["envvalet"]}


def test_detects_nothing(tmp_path):
    env, _ = make_env(tmp_path)
    code, out = install(env)
    assert code == 1 and "no supported agents" in out


def test_cursor_keeps_other_servers_and_is_idempotent(tmp_path):
    cfg = tmp_path / ".cursor" / "mcp.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))
    env, _ = make_env(tmp_path)
    code, out = install(env)
    assert code == 0 and "Cursor" in out and "added" in out
    data = json.loads(cfg.read_text())
    assert data == {"mcpServers": {"other": {"command": "x"}, "envvalet": ENTRY}, "keep": 1}
    assert "already installed" in install(env)[1]
    code, out = install(env, action="uninstall")
    assert "removed" in out
    assert json.loads(cfg.read_text()) == {"mcpServers": {"other": {"command": "x"}}, "keep": 1}


def test_vscode_copilot_config_is_typed(tmp_path):
    env, _ = make_env(tmp_path, tools=("uvx", "code"))
    code, _ = install(env)
    assert code == 0
    data = json.loads((tmp_path / ".copilot" / "mcp-config.json").read_text())
    assert data["mcpServers"]["envvalet"] == {"type": "stdio", **ENTRY}


def test_codex_toml_add_update_remove(tmp_path):
    cfg = tmp_path / ".codex" / "config.toml"
    cfg.parent.mkdir()
    cfg.write_text('model = "x"\n\n[mcp_servers.other]\ncommand = "o"\n')
    env, _ = make_env(tmp_path)
    assert install(env)[0] == 0
    data = tomllib.loads(cfg.read_text())
    assert data["model"] == "x" and data["mcp_servers"]["other"] == {"command": "o"}
    assert data["mcp_servers"]["envvalet"] == ENTRY
    code, out = install(env, source=str(tmp_path / "src"))
    assert "updated" in out
    args = tomllib.loads(cfg.read_text())["mcp_servers"]["envvalet"]["args"]
    assert args[0] == "--from" and args[-1] == "envvalet"
    install(env, action="uninstall")
    data = tomllib.loads(cfg.read_text())
    assert "envvalet" not in data["mcp_servers"] and data["mcp_servers"]["other"]


def test_claude_code_prefers_cli(tmp_path):
    env, calls = make_env(tmp_path, tools=("uvx", "claude"))
    code, out = install(env, "claude-code")
    assert code == 0 and "claude CLI" in out
    assert calls[-1] == [
        "/opt/bin/claude",
        "mcp",
        "add",
        "-s",
        "user",
        "envvalet",
        "--",
        UVX,
        "envvalet",
    ]
    assert not (tmp_path / ".claude.json").exists()


def test_claude_code_without_cli_edits_claude_json(tmp_path):
    (tmp_path / ".claude.json").write_text(json.dumps({"numStartups": 3}))
    env, _ = make_env(tmp_path)
    code, out = install(env, "claude-code")
    assert code == 0 and "restart Claude Code" in out
    data = json.loads((tmp_path / ".claude.json").read_text())
    assert data["numStartups"] == 3
    assert data["mcpServers"]["envvalet"] == {"type": "stdio", **ENTRY}


@pytest.mark.parametrize(
    ("platform", "rel"),
    [("win32", "AppData/Roaming/Claude"), ("darwin", "Library/Application Support/Claude")],
)
def test_claude_desktop_paths(tmp_path, platform, rel):
    (tmp_path / rel).mkdir(parents=True)
    env, _ = make_env(tmp_path, platform=platform)
    assert install(env, "claude-desktop")[0] == 0
    data = json.loads((tmp_path / rel / "claude_desktop_config.json").read_text())
    assert data["mcpServers"]["envvalet"] == ENTRY


def test_claude_desktop_not_on_linux(tmp_path):
    env, _ = make_env(tmp_path)
    code, out = install(env, "claude-desktop")
    assert code == 1 and "not available on this platform" in out


def test_jsonc_file_is_left_alone_with_manual_instructions(tmp_path):
    cfg = tmp_path / ".cursor" / "mcp.json"
    cfg.parent.mkdir()
    original = '{\n  // my servers\n  "mcpServers": {}\n}\n'
    cfg.write_text(original)
    env, _ = make_env(tmp_path)
    code, out = install(env)
    assert code == 1
    assert "isn't plain JSON" in out and "Add this by hand" in out and '"envvalet"' in out
    assert cfg.read_text() == original


def test_dry_run_changes_nothing(tmp_path):
    (tmp_path / ".cursor").mkdir()
    env, _ = make_env(tmp_path)
    lines = []
    assert run_command("install", None, False, True, None, env=env, out=lines.append) == 0
    assert not (tmp_path / ".cursor" / "mcp.json").exists()
    assert any("Agents will start it with" in line for line in lines)


def test_launch_without_uvx_on_path(tmp_path):
    env, _ = make_env(tmp_path, tools=())
    assert Launch.default(env).command == "uvx"
