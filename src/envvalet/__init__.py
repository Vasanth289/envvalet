"""envvalet: masked access to .env files and dotfiles for AI agents."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("envvalet")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0.0.0"
