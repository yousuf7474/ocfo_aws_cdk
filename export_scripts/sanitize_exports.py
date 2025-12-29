#!/usr/bin/env python3
"""
Sanitize exported Connect flow/module JSON files by replacing non-ASCII characters.

This script should be run before deploy_all.py to ensure all JSON files are safe
for Windows console output and don't cause encoding errors during deployment.

Usage:
    python sanitize_exports.py [--export-dir PATH]
"""

import argparse
import json
import os
import re
from pathlib import Path


def sanitize_string(s: str, replacement: str = "?") -> str:
    """Replace non-ASCII characters with a replacement character."""
    if not s:
        return s
    return s.encode('ascii', errors='replace').decode('ascii')


def sanitize_json_content(data, replacement: str = "?"):
    """Recursively sanitize all string values in a JSON structure."""
    if isinstance(data, str):
        return sanitize_string(data, replacement)
    elif isinstance(data, dict):
        return {k: sanitize_json_content(v, replacement) for k, v in data.items()}
    elif isinstance(data, list):
        return [sanitize_json_content(item, replacement) for item in data]
    else:
        return data


def process_file(filepath: Path, dry_run: bool = False) -> dict:
    """Process a single JSON file and sanitize Unicode escape sequences.
    
    This replaces JSON Unicode escapes like \\u2b24 with ASCII-safe alternatives
    directly in the raw file content before JSON parsing.
    
    Returns a dict with:
        - modified: bool - whether the file was modified
        - chars_replaced: int - number of Unicode escapes replaced
        - positions: list - positions where replacements were made
    """
    result = {"modified": False, "chars_replaced": 0, "positions": []}
    
    # Unicode escape patterns that cause Windows console issues
    # Map from Unicode escape to ASCII replacement
    UNICODE_REPLACEMENTS = {
        r'\u2b24': '*',  # ⬤ Black large circle -> asterisk
        r'\u25cf': '*',  # ● Black circle -> asterisk
        r'\u2022': '*',  # • Bullet -> asterisk
        r'\u25a0': '#',  # ■ Black square -> hash
        r'\u2714': '[OK]',  # ✔ Check mark
        r'\u2716': '[X]',   # ✖ X mark
        r'\u26a0': '[!]',   # ⚠ Warning
    }
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            original_content = f.read()
        
        modified_content = original_content
        total_replacements = 0
        positions = []
        
        # Replace known problematic Unicode escapes
        for escape, replacement in UNICODE_REPLACEMENTS.items():
            count = modified_content.count(escape)
            if count > 0:
                pos = modified_content.find(escape)
                positions.append((pos, escape, replacement))
                modified_content = modified_content.replace(escape, replacement)
                total_replacements += count
        
        # Also replace any Unicode escapes for characters > 127
        # Pattern matches \uXXXX where XXXX > 007F
        def replace_high_unicode(match):
            escape = match.group(0)
            codepoint = int(escape[2:], 16)
            if codepoint > 127:
                return '?'
            return escape
        
        # Match \uXXXX patterns (but not \\uXXXX which is already escaped)
        high_unicode_pattern = r'(?<!\\)\\u[0-9a-fA-F]{4}'
        new_content, count = re.subn(high_unicode_pattern, replace_high_unicode, modified_content)
        if count > 0:
            modified_content = new_content
            total_replacements += count
        
        if total_replacements == 0:
            return result
        
        result["chars_replaced"] = total_replacements
        result["positions"] = positions[:5]
        
        if modified_content != original_content:
            result["modified"] = True
            if not dry_run:
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(modified_content)
        
        return result
        
    except Exception as e:
        print(f"  [ERROR] Failed to process {filepath}: {e}")
        return result


def sanitize_exports(export_dir: Path, dry_run: bool = False) -> dict:
    """Sanitize all JSON files in the export directory.
    
    Returns summary statistics.
    """
    stats = {
        "files_scanned": 0,
        "files_modified": 0,
        "total_chars_replaced": 0,
        "modified_files": []
    }
    
    if not export_dir.exists():
        print(f"[ERROR] Export directory not found: {export_dir}")
        return stats
    
    # Process all JSON files
    for json_file in export_dir.rglob("*.json"):
        stats["files_scanned"] += 1
        result = process_file(json_file, dry_run=dry_run)
        
        if result["modified"]:
            stats["files_modified"] += 1
            stats["total_chars_replaced"] += result["chars_replaced"]
            stats["modified_files"].append({
                "path": str(json_file),
                "chars_replaced": result["chars_replaced"],
                "sample_positions": result["positions"]
            })
            action = "Would sanitize" if dry_run else "Sanitized"
            print(f"  [{action}] {json_file.name}: {result['chars_replaced']} non-ASCII chars")
    
    return stats


def main():
    parser = argparse.ArgumentParser(description="Sanitize Connect export JSON files")
    parser.add_argument(
        "--export-dir",
        type=Path,
        default=Path(__file__).parent / "flow_modules_queues_hoo_prompts_exports",
        help="Path to export directory"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be changed without modifying files"
    )
    parser.add_argument(
        "--all-exports",
        action="store_true",
        help="Process all export directories (original and replaced)"
    )
    args = parser.parse_args()
    
    export_dirs = []
    if args.all_exports:
        base_dir = Path(__file__).parent
        export_dirs = [
            base_dir / "flow_modules_queues_hoo_prompts_exports",
            base_dir / "flow_modules_queues_hoo_prompts_exports_replaced",
        ]
    else:
        export_dirs = [args.export_dir]
    
    print("=" * 60)
    print("SANITIZING CONNECT EXPORT FILES")
    print("=" * 60)
    if args.dry_run:
        print("[DRY RUN MODE - no files will be modified]")
    print()
    
    total_stats = {
        "files_scanned": 0,
        "files_modified": 0,
        "total_chars_replaced": 0,
    }
    
    for export_dir in export_dirs:
        if not export_dir.exists():
            continue
        print(f"Processing: {export_dir}")
        stats = sanitize_exports(export_dir, dry_run=args.dry_run)
        total_stats["files_scanned"] += stats["files_scanned"]
        total_stats["files_modified"] += stats["files_modified"]
        total_stats["total_chars_replaced"] += stats["total_chars_replaced"]
        print()
    
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Files scanned: {total_stats['files_scanned']}")
    print(f"Files modified: {total_stats['files_modified']}")
    print(f"Characters replaced: {total_stats['total_chars_replaced']}")
    
    return 0 if total_stats["files_modified"] >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
