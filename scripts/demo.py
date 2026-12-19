"""Record the README demo as an asciicast, using the published envvalet from PyPI.

Every output shown is real: the script runs envvalet against a demo .env of fake secrets and
records the results with typing animation. Only the temp folder's path is shown as
~/myapp/.env, and the read_file header line is left out to keep the frame small.

    uv run --package envvalet python scripts/demo.py demo.cast [version]
    agg --theme dracula --font-size 18 demo.cast docs/demo.gif
"""

import asyncio
import json
import os
import random
import re
import string
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

OUT = Path(sys.argv[1])
VERSION = sys.argv[2] if len(sys.argv) > 2 else "0.2.0"
SHOWN_PATH = "~/myapp/.env"
WIDTH, HEIGHT = 96, 21

rng = random.Random(7)
DIM, GREEN, CYAN, YELLOW, BOLD, RESET = (
    "\x1b[2m",
    "\x1b[32m",
    "\x1b[36m",
    "\x1b[33m",
    "\x1b[1m",
    "\x1b[0m",
)


def fake(n: int) -> str:
    return "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(n))


class Cast:
    def __init__(self) -> None:
        self.t = 0.5
        self.events: list[list] = []

    def out(self, text: str, delay: float = 0.0) -> None:
        self.t += delay
        self.events.append([round(self.t, 3), "o", text.replace("\n", "\r\n")])

    def wait(self, seconds: float) -> None:
        self.t += seconds

    def comment(self, text: str, gap: bool = True) -> None:
        self.out(("\n" if gap else "") + f"{DIM}# {text}{RESET}\n", 0.3)
        self.wait(0.8)

    def typed(self, prefix: str, text: str) -> None:
        self.out(prefix, 0.2)
        for ch in text:
            self.out(ch, rng.uniform(0.025, 0.07))
        self.wait(0.5)
        self.out("\n")

    def shell(self, cmd: str) -> None:
        self.typed(f"{GREEN}${RESET} ", cmd)

    def agent(self, call: str) -> None:
        self.typed(f"{CYAN}{BOLD}agent ›{RESET} {CYAN}", call)
        self.out(RESET)

    def result(self, text: str, pause: float = 1.5) -> None:
        # Wrap long lines at word boundaries, as a terminal user would see them reflowed.
        text = "\n".join(
            "\n".join(textwrap.wrap(line, WIDTH - 1, break_long_words=False)) or line
            for line in text.rstrip("\n").split("\n")
        )
        text = re.sub(r"(<masked[^>]*>)", rf"{YELLOW}\1{RESET}", text)
        self.out(text.rstrip("\n") + "\n", 0.4)
        self.wait(pause)

    def clear(self) -> None:
        self.out("\x1b[2J\x1b[H", 0.2)

    def save(self, path: Path) -> None:
        header = {"version": 2, "width": WIDTH, "height": HEIGHT, "env": {"TERM": "xterm-256color"}}
        lines = [json.dumps(header)] + [json.dumps(e) for e in self.events]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def main() -> None:
    folder = Path(tempfile.mkdtemp())
    env_file = folder / ".env"
    env_file.write_text(
        "# myapp\n"
        f"OPENAI_API_KEY=sk-proj-{fake(40)}\n"
        f"DATABASE_URL=postgres://app:{fake(12)}@db.internal:5432/app\n"
        "DB_PASSWORD=hunter2\n"
        "DEBUG=true\n"
        "PORT=8080\n",
        encoding="utf-8",
        newline="\n",
    )
    run_env = {**os.environ, "ENVVALET_HOME": str(folder / "home")}

    def shown(text: str) -> str:
        for form in (str(env_file), env_file.as_posix()):
            text = text.replace(form, SHOWN_PATH)
        return text

    cast = Cast()
    cast.comment(
        "Without envvalet, an agent that reads .env sends your keys to the model:", gap=False
    )
    cast.shell("cat .env")
    cast.result(env_file.read_text(encoding="utf-8"), pause=3.0)

    params = StdioServerParameters(
        command="uvx",
        args=["-q", f"envvalet@{VERSION}"],
        env={"ENVVALET_HOME": run_env["ENVVALET_HOME"]},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def call(tool: str, **args) -> str:
                r = await session.call_tool(tool, {"path": str(env_file), **args})
                return shown("".join(c.text for c in r.content))

            cast.clear()
            cast.comment(
                "With envvalet, the agent reads it through MCP. Secret values come back masked:",
                gap=False,
            )
            cast.agent('read_file(".env")')
            masked = (await call("read_file")).split("\n", 1)[1]  # drop the header line
            cast.result(masked, pause=3.5)

            cast.comment("It can add keys, but can't write secret values. It asks you instead:")
            cast.agent('add_key(".env", "STRIPE_SECRET_KEY")')
            cast.result(await call("add_key", key="STRIPE_SECRET_KEY"), pause=1.0)
            cast.agent('request_secret(".env", "STRIPE_SECRET_KEY")')
            cast.result(await call("request_secret", key="STRIPE_SECRET_KEY"), pause=3.0)

            cast.clear()
            cast.comment(
                "You type the secret in your own terminal. It never enters the chat:", gap=False
            )
            set_cmd = f"uvx envvalet set STRIPE_SECRET_KEY --file {SHOWN_PATH}"
            cast.shell(set_cmd)
            done = subprocess.run(
                [
                    "uvx",
                    "-q",
                    f"envvalet@{VERSION}",
                    "set",
                    "STRIPE_SECRET_KEY",
                    "--file",
                    str(env_file),
                    "--stdin",
                ],
                input=f"sk_live_{fake(40)}\n",
                capture_output=True,
                text=True,
                env=run_env,
                check=True,
            )
            cast.out("Value for STRIPE_SECRET_KEY (input hidden): ", 0.4)
            cast.wait(1.8)  # the user types; nothing is echoed
            cast.out("\n")
            cast.result(shown(done.stdout), pause=1.5)

            cast.agent('list_keys(".env")')
            keys = json.loads(await call("list_keys"))["keys"]
            rows = [
                f"  {k['key']:<18} {k['status']:<7} {k.get('type', ''):<16} "
                f"{('fp:' + k['fingerprint']) if k.get('status') == 'masked' else ''}".rstrip()
                for k in keys
            ]
            cast.result("\n".join(rows), pause=1.0)
            cast.comment(
                "The agent can see it's set and matches your fingerprint. It never saw the value."
            )
            cast.wait(4.0)

    cast.save(OUT)
    print(f"wrote {OUT} ({cast.t:.0f}s)")


asyncio.run(main())
