# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.1] - 2026-12-21

### Security

- Shell rc files: secrets that aren't in a plain `KEY=value` at the start of a line are now masked. This covers a second assignment on a line, assignments inside commands, `declare`/`typeset`/`readonly`, `+=`, arrays and continued lines, passwords and auth headers in aliases, `${KEY:-value}`, and `name: value` text such as heredocs. Agents can't write secrets in these forms either.
- More key names count as secret: `KEYS`, `TOKENS`, `SECRETS`, `PASSWORDS`, `PAT`, `PASSPHRASE`, `PASSCODE`, `CRED(S)`, and camelCase names such as `accessKey`.
- Comments such as `# db password: hunter2` are masked when the value contains a digit.

### Fixed

- When a config or secrets folder isn't writable, `envvalet install`, `envvalet set` and the tools now say which folder it is, who owns it and how to check, instead of showing `[Errno 13]` and a temporary file name.
- Removing or setting a key no longer deletes other code on the same line, such as `API_TOKEN` in `export A=1; export API_TOKEN=...`, or breaks a value that goes on over more lines. envvalet refuses the edit and says why.
- Masking no longer slows to a crawl on very long unbroken lines.

### Changed

- `envvalet install` and `uninstall` now let you pick the agents from a checkbox list, with nothing selected at first, instead of using every agent found. `--yes` still means all of them.
- Releases start when a release branch is merged to `main`, not from a tag. See `RELEASING.md`.

## [0.2.0] - 2026-12-19

### Changed

- Renamed from keyhush to envvalet, because another open-source secret-masking tool for Claude Code is also called keyhush. The package, command, MCP Registry name (`io.github.Vasanth289/envvalet`), GitHub repo and `ENVVALET_HOME` variable all use the new name. The fingerprint key now lives in an `envvalet` config folder, so fingerprints from keyhush won't match.
- Package summary and keywords now use the words people search for on PyPI ("agent secrets", "MCP secrets", "API keys").

## [0.1.1] - 2026-12-19

### Fixed

- MCP Registry name: `io.github.Vasanth289/keyhush`. The registry matches the GitHub owner's case, so 0.1.0 couldn't be listed there. No code changes.

## [0.1.0] - 2026-12-19

### Added

- `keyhush install` / `keyhush uninstall`: register keyhush with Claude Code, Claude Desktop, Cursor, VS Code (Copilot) and Codex, keeping their other servers.
- Write tools: `add_key`, `remove_key`, `rename_key`, `set_value` (non-secret keys only), `edit_file` (find-and-replace on the masked view), `write_example`, and `request_secret`, which returns the command for the user to type a secret in.
- `keyhush set KEY --file PATH`: type a secret with hidden input, or pipe it in with `--stdin`.
- Every write is atomic, keeps the file's line endings, BOM and permissions, and is refused if it would add a secret value.
- Read tools: `read_file` (masked view), `list_keys`, `compare_files`.
- Masking: every value in .env files except a minimal allowlist; secret-looking values in shell rc files; known token formats and URL passwords anywhere.
- Project setup: MCP server skeleton with agent instructions, CLI entry point, CI on Windows, macOS and Linux.
