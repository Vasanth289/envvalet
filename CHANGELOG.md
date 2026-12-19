# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Read tools: `read_file` (masked view), `list_keys`, `compare_files`.
- Masking: every value in .env files except a minimal allowlist; secret-looking values in shell rc files; known token formats and URL passwords anywhere.
- Project setup: MCP server skeleton with agent instructions, CLI entry point, CI on Windows, macOS and Linux.
