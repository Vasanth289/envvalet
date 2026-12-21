# envvalet v1 spec

envvalet is an MCP server that lets AI agents read and edit `.env` files and other dotfiles without ever seeing the secret values in them. Values are masked on the way out, and the agent can only add, remove or rename keys. Real secrets are typed in by the user through a local command.

Status: draft, 2026-12-19.

## 1. Goals and non-goals

**Goals**

- An agent can answer "which keys exist, which are empty, which are the same across files" without seeing a value.
- An agent can change the *structure* of a secrets file (add, remove, rename keys, comments, `.env.example`) without being able to write or damage a secret.
- Works with any agent that supports MCP, on Windows, macOS and Linux, with no setup step and no extra binaries.
- One command to install and register.

**Non-goals (stated in README and SECURITY.md)**

- envvalet does not stop an agent from reading a file through its shell (`cat .env`) or its built-in Read tool. It gives the agent a safe path and tells it to use that path; it is not a sandbox.
- It does not protect secrets already in the process environment (`printenv`), or values the user pastes into the chat.
- It is not a secrets manager. Values stay in the user's files.

## 2. What the agent sees

### Masked view

```
# --- credentials ---
OPENAI_API_KEY=<masked:openai-key fp:3fa9c2>
DATABASE_URL=postgres://app_user:<masked fp:9b01de>@db.internal:5432/prod_db
DB_PASSWORD=<masked fp:c21e07>
EMPTY_SECRET=
PORT=8080
```

- Structure is preserved: comments, blank lines, order, `export` prefixes, quotes.
- An empty value is shown as empty (`KEY=`), so the agent can tell "not set" from "set".
- `masked:<type>`: a detected type, when a known token format matches (openai-key, anthropic-key, aws-access-key, github-token, stripe-live, stripe-test, jwt, private-key, …). Omitted when unknown.
- `fp:<6 hex>`: a fingerprint, `HMAC-SHA256(machine_key, value)` truncated to 6 hex characters. The same value gives the same fingerprint across files, so the agent can compare values. The machine key is 32 random bytes created on first use and stored only in the user's config folder (§7). Without it, a fingerprint can't be reversed or guessed, even for short passwords.
- **Length is never shown.** It narrows guessing for human-chosen passwords.
- No partial values (no first or last characters).
- URLs with credentials show everything except the password.

The mask format `<masked…>` is deliberately not a valid value, and every write path refuses a value that contains it (§4).

### Which values are masked

| File kind | Examples | Policy |
|---|---|---|
| **Secret files** | `.env`, `.env.*`, `*.env`, `.envrc` | Mask **every** value except keys on the allowlist. Pattern detection misses human-chosen passwords (`DB_PASSWORD=hunter2`, `ADMIN_PIN=4821`), so nothing is shown by guessing. |
| **Mixed files** | `.zshrc`, `.bashrc`, `.bash_profile`, `.profile`, `.zprofile`, `.zshenv` | Mask a value when any rule hits: the key name contains a secret word; the value matches a known token format; the value contains a URL password; the value is long and high-entropy. Everything else (PATH, aliases, EDITOR) is shown. |
| **Anything else** | `.pem`, `id_rsa`, `config.json`, unknown files | **Refused**, with a message naming the supported kinds. Never fall back to showing raw content. |

Allowlist (shown in clear in secret files), kept minimal: `PORT`, `HOST`, `DEBUG`, `LOG_LEVEL`, `NODE_ENV`, `ENVIRONMENT`, `TZ`. Even for these, a URL password inside the value is still masked.

Secret words in key names (case-insensitive, as a whole segment between `_`): `KEY`, `APIKEY`, `TOKEN`, `SECRET`, `PASSWORD`, `PASSWD`, `PASSPHRASE`, `PASSCODE`, `PASS`, `PWD`, `PIN`, `PAT`, `AUTH`, `CRED(S)`, `CREDENTIAL(S)`, `PRIVATE`, `SESSION`, `COOKIE`, `SALT`, `SIGNATURE`, `DSN`, `WEBHOOK`. Plurals of `KEY`, `TOKEN`, `SECRET` and `PASSWORD` count too, and camelCase names are split (`accessKey`).

Text that isn't an assignment at the start of a line (commands, aliases, heredocs, comments) is scanned as well: `NAME=value` anywhere, `--name value`, `name: value`, `${NAME:-value}`, `Authorization` headers, passwords given to `curl -u`, `mysql -p`, `sshpass -p` and `redis-cli -a`, and long random strings. Values that are only references (`$TOKEN`, `$(op read …)`) are shown. In comments, `name: value` is masked only if the value has a digit, so prose stays readable.

v1 formats: dotenv and POSIX-shell assignments (`export KEY=value`, `KEY=value`). Later: `.npmrc`, `.netrc`, `.pypirc`, AWS `credentials`, JSON/YAML/TOML.

## 3. MCP tools

All tools take file paths (absolute, or relative to the server's working directory; `~` is expanded). Every tool result is either masked data or an error message; a tool never returns a secret value.

| Tool | Kind | What it does |
|---|---|---|
| `read_file(path)` | read | The masked view of the file. |
| `list_keys(path)` | read | One row per key: name, line, `masked` / `empty` / `clear` (shown), detected type, fingerprint, and whether it is commented out. |
| `compare_files(path_a, path_b)` | read | Keys only in A, only in B, in both with the same value, in both with different values (via fingerprints). Covers `.env` vs `.env.example` and `.env` vs `.env.prod`. |
| `add_key(path, key, comment?, after_key?)` | write | Adds `KEY=` (empty). Fails if the key exists. Creates the file if missing. |
| `remove_key(path, key)` | write | Removes the key's line(s), including a multi-line value. |
| `rename_key(path, old, new)` | write | Renames, keeping the value untouched. |
| `set_value(path, key, value)` | write | Only for allowlisted keys. Refused for everything else, with the `request_secret` hint. |
| `edit_file(path, old_text, new_text)` | write | Find-and-replace on the masked view, applied to the real file. `old_text` must occur once in `read_file`'s output and not overlap a masked value; `new_text` can't hold a mask marker, a known token or a URL password. For PATH, aliases, comments and other non-secret text. |
| `write_example(path, output?)` | write | Writes `.env.example` (default) with every value emptied, comments and order kept. Refuses to overwrite unless `overwrite=true`. |
| `request_secret(path, key)` | none | Changes nothing. Returns the exact command for the user to type, e.g. `uvx envvalet set OPENAI_API_KEY --file /abs/path/.env`. |

Tool annotations: read tools are marked `readOnlyHint`; write tools `destructiveHint=false` except `remove_key`.

The server sends MCP `instructions` on connect: never read `.env` and rc files directly or with the shell; use these tools; never ask the user to paste a secret into the chat; use `request_secret` instead. Tool descriptions repeat the essentials, since some clients ignore `instructions`.

## 4. Writes

- **Byte-preserving.** The parser keeps each line's original text. Only the lines an operation touches change; line endings (LF/CRLF), BOM, quoting, comments and trailing newline are kept.
- **Atomic.** Write to a temp file in the same folder, then `os.replace`. Keep the original file's permissions.
- **Nothing else on the line is lost.** `remove_key`, `set_value` and `envvalet set` refuse to touch a line that holds other code, or an unquoted value that goes on over more lines.
- **Guards.** Refuse any value or comment containing `<masked`. Refuse invalid key names (`^[A-Za-z_][A-Za-z0-9_]*$`). Refuse duplicates on add.
- **No value ever travels through the model** except allowlisted ones in `set_value`.
- **One guard on every result.** After any tool edit, the whole file is parsed again; the write is refused if any assignment the policy treats as secret holds a value the file didn't already contain. This catches partial edits (e.g. replacing just `NEW_KEY=` with `NEW_KEY=hunter2`).

## 5. User CLI

```
envvalet                     # run the MCP server on stdio (what agents launch)
envvalet set KEY --file PATH # prompt for the value with hidden input, write it
envvalet set KEY --file PATH --stdin   # read the value from a pipe (op read … | envvalet set …)
envvalet install             # register the server with the agents the user picks
envvalet --version
```

`set` never echoes the value and prints only the key and the new fingerprint.

## 6. Install and distribution

- Published to PyPI as `envvalet`; agents launch it with `uvx envvalet` (no clone, no virtualenv).
- `envvalet install` detects installed agents and registers envvalet with each, keeping other entries: Claude Code (`claude mcp add -s user`, or `~/.claude.json` without the CLI), Claude Desktop (Windows, macOS), Cursor (`~/.cursor/mcp.json`), VS Code (the Copilot config `~/.copilot/mcp-config.json`, VS Code's recommended place for new servers), Codex (`~/.codex/config.toml`). The user picks from a checkbox list of the agents found, with nothing selected at first; `--agent` names them instead, and only `--yes` acts on all of them. `--dry-run` shows what was found, and `envvalet uninstall` reverses it. Agents launch the absolute path of `uvx`, since GUI apps may not inherit the shell's PATH. A config it can't parse safely (e.g. JSON with comments) is left untouched and the entry is printed to add by hand.
- Listed in the official MCP Registry (`server.json`, `mcp-name: io.github.Vasanth289/envvalet` in the README).
- Releases: merging a release branch to `main` triggers GitHub Actions, which tests, publishes to PyPI with trusted publishing (no API token) and the MCP Registry, then tags the version. See `RELEASING.md`.

## 7. Cross-platform rules

- Pure Python, standard library plus `mcp`. No native binaries, nothing downloaded at runtime.
- Nothing is ever written to stdout except MCP protocol messages; logs go to stderr.
- Config folder (machine key): `%LOCALAPPDATA%\envvalet` on Windows, `~/Library/Application Support/envvalet` on macOS, `$XDG_CONFIG_HOME/envvalet` (default `~/.config/envvalet`) on Linux. The key file is created with `0600` permissions where the OS supports them.
- Files are read and written as bytes and decoded as UTF-8 (with BOM handled), so CRLF files from Windows stay CRLF.
- CI runs the tests on `ubuntu-latest`, `macos-latest` and `windows-latest`, on Python 3.11 and 3.13, plus a job that installs the built wheel and starts the server, to prove the documented install works.

## 8. Repo and project practice

- License: MIT. Solo-maintained: README says pull requests are not accepted; issues are welcome.
- `SECURITY.md`: private reporting through GitHub, and the threat model from §1.
- Tests never contain realistic-looking secrets in source: fake tokens are built at runtime, so GitHub push protection and scanners aren't triggered.
- Versioning: SemVer, `0.x` until the tool list is stable. `CHANGELOG.md` per release.

## 9. Milestones

1. **Setup** — project, CI, license, docs skeleton. *(done)*
2. **Core** — round-trip dotenv/shell parser, classifier, masker, fingerprint; thorough tests. *(done)*
3. **Read tools** — `read_file`, `list_keys`, `compare_files`; server `instructions`. *(done)*
4. **Write tools and CLI** — `add_key`, `remove_key`, `rename_key`, `set_value`, `edit_file`, `write_example`, `request_secret`, `envvalet set`. *(done)*
5. **Install** — `envvalet install` / `uninstall` for the five agents above. *(done; Cursor's format follows community docs, as its own docs couldn't be checked)*
6. **Release 0.1.0** — release workflow (PyPI trusted publishing, MCP Registry, GitHub Release), `server.json`, `request_secret` returns `uvx envvalet set …` for PyPI installs. Then: PyPI trusted publisher, make the repo public, tag `v0.1.0`.

## 10. Open questions

- Let users extend the allowlist and secret words (a `[tool.envvalet]` table or `~/.config/envvalet/config.toml`)? Proposed: not in 0.1.0.
- Copyright holder name in `LICENSE`: currently the GitHub handle `Vasanth289`.
