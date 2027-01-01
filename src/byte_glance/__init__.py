"""Byte Glance package metadata and application entry point."""

from ._release import __CODE_NAME__ as __CODE_NAME__
from ._release import __VERSION__ as __VERSION__

__version__ = __VERSION__


def main() -> int:
    from .app import main as run

    return run()
