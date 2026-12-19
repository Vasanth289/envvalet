import subprocess
import sys

from envvalet import __version__
from envvalet.server import INSTRUCTIONS, create_server


def test_version_flag():
    out = subprocess.run(
        [sys.executable, "-m", "envvalet", "--version"], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == f"envvalet {__version__}"


def test_server_has_instructions():
    server = create_server()
    assert server.instructions == INSTRUCTIONS
    assert "request_secret" in INSTRUCTIONS
