#!/usr/bin/env python3
"""
Update AWS ARNs in exported assets to use a new region and account id.

The script walks common export folders (lexbots, lambdas, flows, modules, and
scripts/output by default), finds ARN strings, and rewrites only the region and
account portions while keeping the rest of the ARN intact.

Usage:
  python scripts/update_export_arns.py <region> <account-id>

Optional flags:
  --paths        One or more paths (relative to repo root) to scan. Defaults to
                 the typical export folders.
  --extensions   File extensions to process. Defaults to .json and .txt.
  --root         Base directory to resolve --paths against. Defaults to the repo
                 root (one level above this script).
  --dry-run      Show what would change without writing files.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable, Tuple

# Matches arn:<partition>:<service>:<region>:<account>:<rest>
# Region can be empty for some services (e.g., IAM); account is 12 digits.
ARN_REGEX = re.compile(
    r"arn:(?P<partition>aws[\w-]*):"
    r"(?P<service>[^:]*):"
    r"(?P<region>[^:]*):"
    r"(?P<account>\d{12})"
    r"(?P<rest>:[^\s\"']+)"
)

DEFAULT_PATHS = [
    "lexbots",
    "lambdas",
    "flows",
    "modules",
    "queues",
    "hours_of_operations",
    "dynamodb",
    "scripts/output",
]

DEFAULT_EXTENSIONS = {".json", ".txt"}


def update_arns(text: str, region: str, account_id: str) -> Tuple[str, int]:
    """Replace region and account id inside ARN strings."""
    replacements = 0

    def replacer(match: re.Match) -> str:
        nonlocal replacements
        replacements += 1
        return (
            f"arn:{match.group('partition')}:"
            f"{match.group('service')}:"
            f"{region}:"
            f"{account_id}"
            f"{match.group('rest')}"
        )

    new_text = ARN_REGEX.sub(replacer, text)
    return new_text, replacements


def iter_target_files(paths: Iterable[Path], extensions: set[str]) -> Iterable[Path]:
    """Yield files with desired extensions under the provided paths."""
    for path in paths:
        if not path.exists():
            continue
        if path.is_file():
            if path.suffix.lower() in extensions:
                yield path
            continue
        for file_path in path.rglob("*"):
            if file_path.is_file() and file_path.suffix.lower() in extensions:
                yield file_path


def process_file(path: Path, region: str, account_id: str, dry_run: bool) -> int:
    """Update ARNs in a file; return number of replacements."""
    try:
        original = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return 0  # Skip non-text files

    updated, replacements = update_arns(original, region, account_id)
    if replacements and not dry_run:
        path.write_text(updated, encoding="utf-8")
    return replacements


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rewrite AWS ARN region/account ids.")
    parser.add_argument("region", help="Target AWS region (e.g., us-east-1).")
    parser.add_argument("account_id", help="Target 12-digit AWS account id.")
    parser.add_argument(
        "--paths",
        nargs="+",
        default=DEFAULT_PATHS,
        help="Paths to scan (relative to --root).",
    )
    parser.add_argument(
        "--extensions",
        nargs="+",
        default=sorted(DEFAULT_EXTENSIONS),
        help="File extensions to include (e.g., .json .txt).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Base directory for resolving paths.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report changes without writing files.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    region = args.region
    account_id = args.account_id
    extensions = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in args.extensions}
    root = args.root

    target_paths = [root / Path(p) for p in args.paths]

    total_files = 0
    changed_files = 0
    total_replacements = 0

    for file_path in iter_target_files(target_paths, extensions):
        total_files += 1
        replacements = process_file(file_path, region, account_id, args.dry_run)
        if replacements:
            changed_files += 1
            total_replacements += replacements
            print(f"{'[DRY-RUN] ' if args.dry_run else ''}Updated {replacements:3d} ARN(s): {file_path}")

    print(
        f"Scanned {total_files} file(s); "
        f"{'would update' if args.dry_run else 'updated'} "
        f"{changed_files} file(s) with {total_replacements} replacement(s)."
    )


if __name__ == "__main__":
    main()



