"""Command-line entry point for transient-dossier (`tdx`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from transient_dossier import __version__
from transient_dossier.adapters.tns import format_sync_summary, sync_tns
from transient_dossier.config import load_tns_credentials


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
    subparsers = parser.add_subparsers(dest="command")

    tns_parser = subparsers.add_parser("tns", help="TNS data commands")
    tns_sub = tns_parser.add_subparsers(dest="tns_command", required=True)

    sync_parser = tns_sub.add_parser(
        "sync",
        help="Download TNS public-objects CSVs and load into DuckDB",
    )
    sync_parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Root data directory (default: ./data)",
    )
    sync_parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional path to a .env file with TNS credentials",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "tns" and args.tns_command == "sync":
        credentials = load_tns_credentials(env_file=args.env_file)
        summary = sync_tns(credentials=credentials, data_dir=args.data_dir)
        print(format_sync_summary(summary))
        return 0

    parser.error(f"Unhandled command: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
