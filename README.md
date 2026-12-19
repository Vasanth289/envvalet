# keyhush

Let AI agents read and edit your `.env` files without seeing your secrets.

> **Status: in development.** Not yet published. See [SPEC.md](SPEC.md) for the design.

When a coding agent reads a `.env` file, every API key and password in it is sent to the model provider. keyhush is an [MCP](https://modelcontextprotocol.io) server that gives agents a safe way in: every secret value comes back masked, and agents can add, remove and rename keys but never write a secret. You type real values yourself with `keyhush set`.

```
OPENAI_API_KEY=<masked:openai-key fp:3fa9c2>
DATABASE_URL=postgres://app_user:<masked fp:9b01de>@db.internal:5432/prod_db
EMPTY_SECRET=
PORT=8080
```

Works with any MCP-capable agent (Claude Code, Cursor, VS Code, Codex, Claude Desktop, …) on Windows, macOS and Linux.

## What it doesn't do

keyhush gives agents a safe path and tells them to use it. It can't stop an agent that reads the file another way, such as `cat .env` in a shell. See [SECURITY.md](SECURITY.md).

## Contributing

This project is maintained by one person and doesn't accept pull requests. Bug reports and ideas are welcome as [issues](https://github.com/Vasanth289/keyhush/issues).

## License

[MIT](LICENSE)
