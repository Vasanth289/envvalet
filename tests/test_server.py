"""End to end: start `python -m keyhush` over stdio, as an agent does, and call its tools."""

import json
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests import fakes

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def project(tmp_path):
    secret = fakes.openai()
    (tmp_path / ".env").write_text(
        f"PORT=8080\nOPENAI_API_KEY={secret}\nDB_PASSWORD=hunter2\nNEW_KEY=\n# OLD=x\n",
        encoding="utf-8",
        newline="\n",
    )
    (tmp_path / ".env.example").write_text(
        "PORT=\nOPENAI_API_KEY=\nUNUSED=\n", encoding="utf-8", newline="\n"
    )
    (tmp_path / ".env.prod").write_text(
        f"PORT=80\nOPENAI_API_KEY={secret}\nDB_PASSWORD=other\n", encoding="utf-8", newline="\n"
    )
    (tmp_path / "config.json").write_text('{"token": "x"}', encoding="utf-8", newline="\n")
    return tmp_path, secret


async def call(tmp_path, tool: str, **args):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "keyhush"],
        env={"KEYHUSH_HOME": str(tmp_path / "khome")},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert "request_secret" in init.instructions
            result = await session.call_tool(tool, args)
            text = "".join(c.text for c in result.content)
            return result.is_error, text


async def test_read_file_masks(project):
    tmp, secret = project
    err, text = await call(tmp, "read_file", path=str(tmp / ".env"))
    assert not err
    assert secret not in text
    assert "hunter2" not in text
    assert "PORT=8080" in text
    assert "OPENAI_API_KEY=<masked:openai-key fp:" in text
    assert "NEW_KEY=\n" in text


async def test_list_keys(project):
    tmp, _ = project
    err, text = await call(tmp, "list_keys", path=str(tmp / ".env"))
    assert not err
    rows = {r["key"]: r for r in json.loads(text)["keys"]}
    assert rows["PORT"]["status"] == "clear"
    assert rows["OPENAI_API_KEY"]["type"] == "openai-key"
    assert rows["NEW_KEY"]["status"] == "empty"
    assert rows["OLD"]["commented_out"] is True
    assert "hunter2" not in text


async def test_compare_files(project):
    tmp, secret = project
    err, text = await call(
        tmp, "compare_files", path_a=str(tmp / ".env"), path_b=str(tmp / ".env.prod")
    )
    assert not err
    result = json.loads(text)
    assert result["same_value"] == ["OPENAI_API_KEY"]
    assert {d["key"] for d in result["different_value"]} == {"PORT", "DB_PASSWORD"}
    assert result["only_in_a"] == ["NEW_KEY"]
    assert secret not in text and "hunter2" not in text


async def test_compare_with_example(project):
    tmp, _ = project
    _, text = await call(
        tmp, "compare_files", path_a=str(tmp / ".env"), path_b=str(tmp / ".env.example")
    )
    result = json.loads(text)
    assert result["only_in_b"] == ["UNUSED"]
    assert "DB_PASSWORD" in result["only_in_a"]


async def test_unsupported_file_is_refused(project):
    tmp, _ = project
    err, text = await call(tmp, "read_file", path=str(tmp / "config.json"))
    assert err
    assert "doesn't support 'config.json'" in text
    assert "token" not in text.split("doesn't support")[0]


async def test_missing_file(project):
    tmp, _ = project
    err, text = await call(tmp, "read_file", path=str(tmp / "nope" / ".env"))
    assert err
    assert "No such file" in text
