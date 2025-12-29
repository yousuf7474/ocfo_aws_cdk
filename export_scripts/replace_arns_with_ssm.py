#!/usr/bin/env python3
"""
Replace ARN strings in repository files with SSM dynamic references.

Usage examples (from repo root):

  python scripts/replace_arns_with_ssm.py --dry-run
  python scripts/replace_arns_with_ssm.py --version 5
  python scripts/replace_arns_with_ssm.py --root flows --ext .json

Defaults:
  - Reads ARN -> SSM mappings from scripts/output/arn_ssm_mappings.json.
  - Scans the whole repo (minus default excludes) for .json files.
  - Replaces each ARN with {{resolve:ssm:<ssm_path>:<version>}} using
    the version passed via --version (default: latest).

Safe guards:
  - Dry run mode shows what would change without writing.
  - Optional backups per file with --backup.
  - Skips non-text files and excluded directories to avoid noise.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, Iterable, Tuple

DEFAULT_EXTENSIONS = {".json"}
DEFAULT_EXCLUDES = {
    ".git",
    ".idea",
    ".venv",
    "__pycache__",
    "node_modules",
    "lambda_exports",
    "output",  # holds mapping/output artifacts we generally do not rewrite
}


def load_mappings(path: Path) -> Dict[str, str]:
    """
    Load an ARN -> SSM parameter mapping file.

    The file may either be a flat dict {arn: ssm_param} or an object with
    an "arn_to_ssm_parameter" key.
    """
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict) and "arn_to_ssm_parameter" in data:
        mapping = data["arn_to_ssm_parameter"]
    else:
        mapping = data

    if not isinstance(mapping, dict):
        raise ValueError("Mapping file must contain a dictionary of ARN->SSM entries")

    # Normalize keys/values to strings
    normalized: Dict[str, str] = {}
    for arn, ssm_param in mapping.items():
        if not isinstance(arn, str) or not isinstance(ssm_param, str):
            raise ValueError("All ARN mapping keys and values must be strings")
        normalized[arn] = ssm_param

    return normalized


def iter_files(
    root: Path, extensions: set[str], excludes: set[str]
) -> Iterable[Path]:
    """Yield files under root matching extensions, skipping excluded dirs."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in excludes]
        for name in filenames:
            if Path(name).suffix in extensions:
                yield Path(dirpath) / name


def build_dynamic_ref(ssm_param: str, version: str) -> str:
    """Return the CloudFormation dynamic reference string for a parameter."""
    suffix = f":{version}" if version else ""
    return f"{{{{resolve:ssm:{ssm_param}{suffix}}}}}"


def replace_in_text(
    text: str, mapping: Dict[str, str], version: str
) -> Tuple[str, Dict[str, int]]:
    """
    Replace ARN strings in text with SSM dynamic references.

    Returns:
      - new text
      - per-ARN replacement counts
    """
    counts: Dict[str, int] = {}
    updated = text

    for arn, ssm_param in mapping.items():
        replacement = build_dynamic_ref(ssm_param, version)
        occurrences = updated.count(arn)
        if occurrences:
            updated = updated.replace(arn, replacement)
            counts[arn] = occurrences

    return updated, counts


def process_file(
    path: Path,
    mapping: Dict[str, str],
    version: str,
    dry_run: bool,
    backup: bool,
) -> Dict[str, int] | None:
    """
    Apply replacements to a single file.

    Returns None if no changes; otherwise a dict of ARN->count replacements.
    """
    try:
        original = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print(f"[SKIP] Non-text file: {path}")
        return None

    new_text, counts = replace_in_text(original, mapping, version)
    if not counts:
        return None

    if dry_run:
        return counts

    if backup:
        backup_path = path.with_suffix(path.suffix + ".bak")
        backup_path.write_text(original, encoding="utf-8")

    path.write_text(new_text, encoding="utf-8")
    return counts


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    default_mapping = Path(__file__).resolve().parent / "output" / "arn_ssm_mappings.json"

    parser = argparse.ArgumentParser(
        description="Replace ARN strings with SSM dynamic references using a mapping file."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=repo_root,
        help=f"Directory to scan (default: repo root {repo_root})",
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=default_mapping,
        help=f"Path to ARN->SSM mapping JSON (default: {default_mapping})",
    )
    parser.add_argument(
        "--ext",
        dest="extensions",
        action="append",
        help=(
            "File extensions to process (default: .json). "
            "Provide multiple --ext flags to add more."
        ),
    )
    parser.add_argument(
        "--exclude",
        dest="excludes",
        action="append",
        help=(
            "Directory names to skip (default excludes common build/output dirs). "
            "Provide multiple --exclude flags to add more."
        ),
    )
    parser.add_argument(
        "--version",
        default="latest",
        help=(
            "Version/label suffix for dynamic references "
            "(used as {{resolve:ssm:<param>:<version>}}). "
            "Set to an integer (e.g., 1) or a label you manage. Default: latest."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show intended replacements without writing files.",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="Write a .bak copy of any file before modifying it.",
    )

    args = parser.parse_args()

    extensions = set(args.extensions) if args.extensions else set(DEFAULT_EXTENSIONS)
    excludes = set(DEFAULT_EXCLUDES)
    if args.excludes:
        excludes.update(args.excludes)

    mapping = load_mappings(args.mapping)

    total_changes: Dict[str, int] = {}
    files_changed = 0

    for file_path in iter_files(args.root.resolve(), extensions, excludes):
        result = process_file(
            file_path, mapping, args.version, args.dry_run, args.backup
        )
        if result:
            files_changed += 1
            for arn, count in result.items():
                total_changes[arn] = total_changes.get(arn, 0) + count
            print(
                f"[{'DRY' if args.dry_run else 'WRITE'}] {file_path} "
                f"({sum(result.values())} replacements)"
            )

    if not files_changed:
        print("No ARN strings were replaced.")
        return

    print(
        f"\nCompleted {'dry run' if args.dry_run else 'replacement'}: "
        f"{files_changed} files updated."
    )
    print(f"Total ARN occurrences replaced: {sum(total_changes.values())}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
