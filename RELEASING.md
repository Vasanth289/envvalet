# Releasing

`main` is what users have. Merging to `main` releases it, so nothing is committed there directly.

```
feature/masking-fix ──┐
feature/npmrc ────────┼──> release/0.2.1 ──> main ──> PyPI, MCP Registry, GitHub release + tag
fix/shared-line ──────┘
```

1. **Start a version.** Create `release/X.Y.Z` from `main`. Set the version in `pyproject.toml` and `server.json` (two places), and add a `## [X.Y.Z]` section to `CHANGELOG.md`.
2. **Work on feature branches.** Create `feature/<name>` or `fix/<name>` from the release branch, add a changelog line, and merge it back with a pull request once CI passes.
3. **Test the release branch.** Try the real thing, not only the tests: `uvx --from . envvalet --version`, or `uvx envvalet install --from-source .` to use it in an agent.
4. **Release.** Set the date in `CHANGELOG.md`, then open a pull request from `release/X.Y.Z` to `main`. CI checks that the version is new and has notes. GitHub allows the merge only when the `CI passed` check is green, which needs every test and install job on Windows, macOS and Linux to pass. Merging it publishes the release.

After a successful release, the workflow deletes the `feature/` and `fix/` branches that were merged into it. Release branches are kept. Clean up local copies with `git fetch --prune` and `git branch -d <name>`.

## Choosing the version

- **Patch** (0.2.1): fixes only.
- **Minor** (0.3.0): new features, or a breaking change while the version is 0.x.

## If a release fails

Fix the cause and use **Re-run failed jobs** on the workflow run. The tag is created last, so a version without a tag isn't fully released. A version on PyPI can't be replaced: if it's broken, yank it there and release the next patch.

Dependabot opens its pull requests against `main`. Change the base to the current release branch before merging.
