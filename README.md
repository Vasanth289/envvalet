# keyhush

Let AI agents read and edit your `.env` files without seeing your secrets.

<!-- mcp-name: io.github.Vasanth289/keyhush -->

See [SPEC.md](https://github.com/Vasanth289/keyhush/blob/main/SPEC.md) for the design.

When a coding agent reads a `.env` file, every API key and password in it is sent to the model provider. keyhush is an [MCP](https://modelcontextprotocol.io) server that gives agents a safe way in: every secret value comes back masked, and agents can add, remove and rename keys but never write a secret. You type real values yourself with `keyhush set`.

![keyhush demo: an agent reads a .env file through keyhush and sees masked values; the user types a new secret in their own terminal](https://raw.githubusercontent.com/Vasanth289/keyhush/main/docs/demo.gif)

```
OPENAI_API_KEY=<masked:openai-key fp:3fa9c2>
DATABASE_URL=postgres://app_user:<masked fp:9b01de>@db.internal:5432/prod_db
EMPTY_SECRET=
PORT=8080
```

Works with any MCP-capable agent (Claude Code, Cursor, VS Code, Codex, Claude Desktop, …) on Windows, macOS and Linux.

## Install

You need [uv](https://docs.astral.sh/uv/). Then register keyhush with the agents on your machine:

```sh
uvx keyhush install            # finds your agents, shows the plan, asks before changing anything
uvx keyhush install --dry-run  # only show what would change
uvx keyhush uninstall          # remove it again
```

Supported: Claude Code, Claude Desktop, Cursor, VS Code (Copilot) and Codex. Restart the agent afterwards. For any other MCP client, add a stdio server that runs `uvx keyhush`.

## Setting a secret

Agents can't write secret values. When one is needed, the agent adds the key and gives you a command to run in your own terminal:

```sh
uvx keyhush set OPENAI_API_KEY --file .env           # prompts with hidden input
op read op://vault/item/key | uvx keyhush set OPENAI_API_KEY --file .env --stdin
```

## What it doesn't do

keyhush gives agents a safe path and tells them to use it. It can't stop an agent that reads the file another way, such as `cat .env` in a shell. See [SECURITY.md](https://github.com/Vasanth289/keyhush/blob/main/SECURITY.md).

## Contributing

This project is maintained by one person and doesn't accept pull requests. Bug reports and ideas are welcome as [issues](https://github.com/Vasanth289/keyhush/issues).

## License

[MIT](https://github.com/Vasanth289/keyhush/blob/main/LICENSE)
