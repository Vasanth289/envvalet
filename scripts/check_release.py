"""Check that this version is ready to release. Used by CI and the release workflow.

    python scripts/check_release.py [--notes FILE]

Checks that every version field matches and that CHANGELOG.md has notes for the version.
Prints `version=X.Y.Z` and `released=true|false` (whether the tag vX.Y.Z exists on origin).
With --notes, writes the version's changelog section to FILE.
"""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str]) -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    server = json.loads((ROOT / "server.json").read_text("utf-8"))
    found = {"server.json": server["version"]}
    found |= {f"server.json packages[{i}]": p["version"] for i, p in enumerate(server["packages"])}
    if bad := {k: v for k, v in found.items() if v != version}:
        sys.exit(f"pyproject.toml says {version}, but: {bad}")

    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    m = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", changelog, re.M | re.S
    )
    if not m or not m[1].strip():
        sys.exit(f"CHANGELOG.md has no notes under [{version}]")
    if argv[:1] == ["--notes"]:
        Path(argv[1]).write_text(m[1].strip() + "\n", "utf-8")

    tag = f"refs/tags/v{version}"
    out = subprocess.run(
        ["git", "ls-remote", "origin", tag], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    print(f"version={version}")
    print(f"released={'true' if out.strip() else 'false'}")


if __name__ == "__main__":
    main(sys.argv[1:])
