# envvalet

Let AI agents read and edit your `.env` files without seeing your secrets.

Like a valet key, which drives the car but won't open the trunk: the agent can do the work, but never holds the secret. (Formerly published as `keyhush`.)

<!-- mcp-name: io.github.Vasanth289/envvalet -->

See [SPEC.md](https://github.com/Vasanth289/envvalet/blob/main/SPEC.md) for the design.

When a coding agent reads a `.env` file, every API key and password in it is sent to the model provider. envvalet is an [MCP](https://modelcontextprotocol.io) server that gives agents a safe way in: every secret value comes back masked, and agents can add, remove and rename keys but never write a secret. You type real values yourself with `envvalet set`.

![envvalet demo: an agent reads a .env file through envvalet and sees masked values; the user types a new secret in their own terminal](https://raw.githubusercontent.com/Vasanth289/envvalet/main/docs/demo.gif)

```
OPENAI_API_KEY=<masked:openai-key fp:3fa9c2>
DATABASE_URL=postgres://app_user:<masked fp:9b01de>@db.internal:5432/prod_db
EMPTY_SECRET=
PORT=8080
```

Works with any MCP-capable agent (Claude Code, Cursor, VS Code, Codex, Claude Desktop, …) on Windows, macOS and Linux.

## Install

You need [uv](https://docs.astral.sh/uv/). Then register envvalet with the agents on your machine:

```sh
uvx envvalet install                 # finds your agents and lets you pick which ones to use
uvx envvalet install --agent cursor  # skip the list and name the agent
uvx envvalet install --dry-run       # only show which agents were found
uvx envvalet uninstall               # pick which agents to remove it from
```

Supported: Claude Code, Claude Desktop, Cursor, VS Code (Copilot) and Codex. Restart the agent afterwards. For any other MCP client, add a stdio server that runs `uvx envvalet`.

## Updating

When your agent starts envvalet, `uvx` looks for a new version (at most every 10 minutes). So restarting the agent is normally enough. To get the latest version right away, run this and then restart the agent:

```sh
uvx envvalet@latest --version
```

You don't need to run `install` again. To stay on one version, change `envvalet` to e.g. `envvalet==0.2.1` in the agent's MCP config.

## Setting a secret

Agents can't write secret values. When one is needed, the agent adds the key and gives you a command to run in your own terminal:

```sh
uvx envvalet set OPENAI_API_KEY --file .env           # prompts with hidden input
op read op://vault/item/key | uvx envvalet set OPENAI_API_KEY --file .env --stdin
```

## What it doesn't do

envvalet gives agents a safe path and tells them to use it. It can't stop an agent that reads the file another way, such as `cat .env` in a shell. See [SECURITY.md](https://github.com/Vasanth289/envvalet/blob/main/SECURITY.md).

## Contributing

This project is maintained by one person and doesn't accept pull requests. Bug reports and ideas are welcome as [issues](https://github.com/Vasanth289/envvalet/issues).

## License

[MIT](https://github.com/Vasanth289/envvalet/blob/main/LICENSE)
