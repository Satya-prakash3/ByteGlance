"""Byte Glance package metadata and application entry point."""

__version__ = "0.1.0"
__CODE_NAME__ = "Rusty Camel"


def main() -> int:
    from .app import main as run

    return run()
