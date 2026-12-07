"""Command-line entry point for transient-dossier (`tdx`)."""

from __future__ import annotations

import argparse
import sys

from transient_dossier import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tdx",
        description=(
            "Benchmark and reference agent for observer-aware transient follow-up."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
