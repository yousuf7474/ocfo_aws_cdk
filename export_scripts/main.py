#!/usr/bin/env python3
"""Coordinated export and ARN replacement runner.

This orchestrates the existing helper scripts in the correct order:
1) Export Connect resources
2) Export Lex bots (latest) and build IAM mappings
3) Build Lex code‑hook → Lambda usage mappings
4) Export Lambdas and derive per-function requirements
5) Export DynamoDB tables
6) Build flow/module/KB mappings and ARN->SSM mappings
7) Produce a replaced copy of flow/module exports with SSM dynamic refs

By default the run deletes prior exports before re-running. Use
`--mode replace` to retain existing exports and overwrite in place.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable

import boto3
from botocore.exceptions import BotoCoreError, ClientError


SCRIPT_DIR = Path(__file__).resolve().parent

# Core paths used throughout the pipeline
FLOW_EXPORT_DIR = SCRIPT_DIR / "flow_modules_queues_hoo_prompts_exports"
FLOW_REPLACED_DIR = SCRIPT_DIR / "flow_modules_queues_hoo_prompts_exports_replaced"
CONNECT_EXPORT_DIR = SCRIPT_DIR / "resources" / "connect"
LEX_EXPORT_DIR = SCRIPT_DIR / "resources" / "lexbots"
LAMBDA_EXPORT_DIR = SCRIPT_DIR / "resources" / "lambdas"
IAM_EXPORT_DIR = SCRIPT_DIR / "resources" / "iam"
DDB_EXPORT_DIR = SCRIPT_DIR / "dynamodb_exports"
OUTPUT_DIR = SCRIPT_DIR / "output"


def _remove_path(path: Path) -> None:
    """Delete a file or directory tree if it exists."""
    if not path.exists():
        return
    if path.is_file():
        path.unlink()
    else:
        shutil.rmtree(path, ignore_errors=True)


def _ensure_dirs(paths: Iterable[Path]) -> None:
    """Create a collection of directories if they are missing."""
    for p in paths:
        p.mkdir(parents=True, exist_ok=True)


def _run_step(name: str, func: Callable[[], None]) -> None:
    """Run a pipeline step with consistent logging and error surfacing."""
    print(f"\n==> {name}")
    try:
        func()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"{name} failed: {exc}") from exc


def _run_script(script_name: str, args: list[str] | None = None) -> None:
    """Execute a sibling Python script with optional CLI arguments."""
    script_path = SCRIPT_DIR / script_name
    if not script_path.exists():
        raise FileNotFoundError(f"Script not found: {script_path}")

    cmd = [sys.executable, str(script_path)]
    if args:
        cmd.extend(args)

    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise RuntimeError(f"{script_name} exited with code {result.returncode}")


def _get_account_id(profile: str, region: str) -> str:
    """Return AWS account ID for the provided profile/region."""
    session = boto3.Session(profile_name=profile, region_name=region)
    sts = session.client("sts")
    try:
        identity = sts.get_caller_identity()
        return str(identity["Account"])
    except (BotoCoreError, ClientError) as exc:
        raise RuntimeError(f"Failed to get account ID for profile {profile}: {exc}") from exc


def _prepare_exports() -> None:
    """Always start with a clean slate by removing prior exports."""
    print("Cleaning all export directories for fresh start...")
    for path in [
        FLOW_EXPORT_DIR,
        FLOW_REPLACED_DIR,
        CONNECT_EXPORT_DIR,
        LEX_EXPORT_DIR,
        LAMBDA_EXPORT_DIR,
        IAM_EXPORT_DIR,
        DDB_EXPORT_DIR,
        OUTPUT_DIR,
    ]:
        _remove_path(path)
        if path.exists():
            print(f"  Deleted: {path}")

    _ensure_dirs(
        [
            FLOW_EXPORT_DIR,
            CONNECT_EXPORT_DIR,
            LEX_EXPORT_DIR,
            LAMBDA_EXPORT_DIR,
            IAM_EXPORT_DIR,
            DDB_EXPORT_DIR,
            OUTPUT_DIR,
        ]
    )
    print("Export directories cleaned and ready.")


def _cleanup_unused_lambdas() -> None:
    """Remove Lambda functions from export directory that are not used in Connect/Lex."""
    import json
    import re
    from pathlib import Path
    
    script_dir = Path(__file__).resolve().parent
    export_dir = script_dir / "resources" / "lambdas"
    output_dir = script_dir / "output"
    
    if not export_dir.exists():
        return
    
    def safe_filename(name: str) -> str:
        """Replace characters not allowed in Windows file names."""
        return "".join("_" if c in "\\/:*?\"<>|" else c for c in name)
    
    def extract_lambda_function_name(lambda_arn: str) -> str:
        """Extract Lambda function name from ARN."""
        match = re.search(r":function:(.+?)(?::|$)", lambda_arn)
        return match.group(1) if match else lambda_arn.split(":")[-1]
    
    # Collect used Lambda function names (both original and sanitized)
    used_function_names: set[str] = set()
    used_safe_names: set[str] = set()

    def _add_used_name(name: str) -> None:
        if not name:
            return
        name = str(name).strip()
        if not name:
            return
        used_function_names.add(name)
        used_safe_names.add(safe_filename(name))

    def _collect_from_connect_exports() -> None:
        """
        Collect Lambda function names from exported Connect resources.

        Connect CDK-format exports list Lambda references in dependencies.lambdas and inventory.json,
        even when the flow content uses Ref placeholders instead of embedding ARNs.
        """
        connect_instances = script_dir / "resources" / "connect" / "instances"
        if not connect_instances.exists():
            return

        for env_dir in connect_instances.iterdir():
            if not env_dir.is_dir():
                continue

            inv_path = env_dir / "inventory.json"
            if inv_path.exists():
                try:
                    inv = json.loads(inv_path.read_text(encoding="utf-8"))
                    for n in (inv.get("lambdas") or []):
                        if isinstance(n, str):
                            _add_used_name(n)
                except Exception as e:
                    print(f"WARNING: Failed reading {inv_path}: {e}")

            for subdir in ("flows", "modules"):
                d = env_dir / subdir
                if not d.exists():
                    continue
                for p in d.glob("*.json"):
                    try:
                        doc = json.loads(p.read_text(encoding="utf-8"))
                        deps = doc.get("dependencies") or {}
                        for n in (deps.get("lambdas") or []):
                            if isinstance(n, str):
                                _add_used_name(n)
                    except Exception as e:
                        print(f"WARNING: Failed reading {p}: {e}")
    
    # Read from flow_module_lex_bedrock_mappings.json
    mappings_file = output_dir / "flow_module_lex_bedrock_mappings.json"
    if mappings_file.exists():
        try:
            with mappings_file.open("r", encoding="utf-8") as f:
                mappings_data = json.load(f)
            
            # Extract Lambda ARNs from flows and modules
            environments = mappings_data.get("environments", {}) or {}
            for env_name, env_data in environments.items():
                for flow in env_data.get("contact_flows", []) or []:
                    for lambda_arn in flow.get("lambda_arns", []) or []:
                        if lambda_arn:
                            fn_name = extract_lambda_function_name(lambda_arn)
                            _add_used_name(fn_name)
                
                for module in env_data.get("contact_flow_modules", []) or []:
                    for lambda_arn in module.get("lambda_arns", []) or []:
                        if lambda_arn:
                            fn_name = extract_lambda_function_name(lambda_arn)
                            _add_used_name(fn_name)
            
            # From lex_bots section
            lex_bots = mappings_data.get("lex_bots", {}) or {}
            for bot_id, bot_info in lex_bots.items():
                for lambda_arn in bot_info.get("lambda_arns", []) or []:
                    if lambda_arn:
                        fn_name = extract_lambda_function_name(lambda_arn)
                        _add_used_name(fn_name)
        except Exception as e:
            print(f"WARNING: Failed to read flow_module_lex_bedrock_mappings.json: {e}")
    
    # Read from lex_code_hook_mappings.json
    lex_hooks_file = output_dir / "lex_code_hook_mappings.json"
    if lex_hooks_file.exists():
        try:
            with lex_hooks_file.open("r", encoding="utf-8") as f:
                hooks_data = json.load(f)
            
            # Extract Lambda ARNs from Lex bot code hooks
            bots = hooks_data.get("bots", {}) or {}
            for bot_id, bot_info in bots.items():
                aliases = bot_info.get("aliases", {}) or {}
                for alias_id, alias_info in aliases.items():
                    locales = alias_info.get("locales", {}) or {}
                    for locale_id, locale_info in locales.items():
                        lambda_arn = locale_info.get("lambda_arn")
                        if lambda_arn:
                            fn_name = extract_lambda_function_name(lambda_arn)
                            _add_used_name(fn_name)
            
            # Also check lambdas section
            lambdas_section = hooks_data.get("lambdas", {}) or {}
            for lambda_arn in lambdas_section.keys():
                if lambda_arn:
                    fn_name = extract_lambda_function_name(lambda_arn)
                    _add_used_name(fn_name)
        except Exception as e:
            print(f"WARNING: Failed to read lex_code_hook_mappings.json: {e}")

    # Include Lambda names referenced by Connect exports (dependencies + inventory)
    _collect_from_connect_exports()
    
    if not used_function_names and not used_safe_names:
        print("No used Lambda functions found in mappings. Skipping cleanup.")
        return
    
    print(f"Found {len(used_function_names)} Lambda function(s) used in Connect/Lex")
    
    # Remove unused Lambda directories
    removed_count = 0
    for function_dir in export_dir.iterdir():
        if not function_dir.is_dir():
            continue
        
        # Directory name is sanitized, so compare against sanitized names
        safe_dir_name = function_dir.name
        if safe_dir_name not in used_safe_names:
            print(f"  Removing unused Lambda: {safe_dir_name}")
            try:
                shutil.rmtree(function_dir)
                removed_count += 1
            except Exception as e:
                print(f"  WARNING: Failed to remove {function_dir}: {e}")
    
    if removed_count > 0:
        print(f"Removed {removed_count} unused Lambda function(s) from export directory.")
    else:
        print("All exported Lambda functions are in use.")


def _copy_exports_for_replacement() -> None:
    """Create a fresh copy of flow exports to run replacements against."""
    if FLOW_REPLACED_DIR.exists():
        _remove_path(FLOW_REPLACED_DIR)

    if not FLOW_EXPORT_DIR.exists():
        raise RuntimeError(
            f"Source flow export directory not found: {FLOW_EXPORT_DIR}. "
            "Run exports first."
        )

    shutil.copytree(FLOW_EXPORT_DIR, FLOW_REPLACED_DIR, dirs_exist_ok=True)
    print(f"Copied flow exports to replacement workspace: {FLOW_REPLACED_DIR}")


def run_pipeline(
    profile: str,
    region: str,
    lex_version: str | None,
    ssm_version: str,
    dry_run_replacements: bool,
) -> None:
    """Execute all scripts in sequence with basic error handling."""
    _prepare_exports()
    account_id = _get_account_id(profile, region)
    print(f"Using account ID: {account_id}")

    steps: list[tuple[str, Callable[[], None]]] = [
        (
            "Export Lex bots (latest) via AWS CLI v2",
            lambda: _run_script(
                "export_lex_bots_latest.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    *(
                        ["--lex-version", lex_version]
                        if lex_version is not None
                        else []
                    ),
                ],
            ),
        ),
        (
            "Export Amazon Connect resources (CDK format)",
            lambda: _run_script(
                "export_connect_resources_cdk.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "--output-dir",
                    str(CONNECT_EXPORT_DIR),
                    "--lex-dir",
                    str(LEX_EXPORT_DIR),
                ],
            ),
        ),
        (
            "Build Lex bot IAM mapping",
            lambda: _run_script(
                "build_lexbot_iam_mapping.py",
                ["--profile", profile, "--region", region],
            ),
        ),
        (
            "Build Lex bot code-hook → Lambda mapping",
            lambda: _run_script(
                "build_lexbot_codehook_mappings.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "--lex-dir",
                    str(LEX_EXPORT_DIR),
                    "--output",
                    str(OUTPUT_DIR / "lex_code_hook_mappings.json"),
                ],
            ),
        ),
        (
            "Export Lambda functions (config + code)",
            lambda: _run_script(
                "export_lambdas.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "--filter-unused",
                ],
            ),
        ),
        (
            "Generate per-Lambda requirements.txt files",
            lambda: _run_script(
                "generate_lambda_requirements.py",
                ["--profile", profile, "--region", region],
            ),
        ),
        (
            "Export DynamoDB tables",
            lambda: _run_script(
                "export_dynamodb_tables.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "--output-dir",
                    str(DDB_EXPORT_DIR),
                ],
            ),
        ),
        (
            "Export Bedrock Knowledge Bases",
            lambda: _run_script(
                "export_bedrock_kb.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                ],
            ),
        ),
        (
            "Export VPC configurations",
            lambda: _run_script(
                "export_vpc_configs.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                ],
            ),
        ),
        (
            "Export Amazon Q in Connect (QIC) configurations",
            lambda: _run_script(
                "export_qic.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                ],
            ),
        ),
        (
            "Build flow/module/Lex/KB mapping JSON",
            lambda: _run_script(
                "build_flow_module_mappings.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "--flows-dir",
                    str(CONNECT_EXPORT_DIR),
                    "--lex-dir",
                    str(LEX_EXPORT_DIR),
                    "--dynamodb-dir",
                    str(DDB_EXPORT_DIR),
                    "--output",
                    str(OUTPUT_DIR / "flow_module_lex_bedrock_mappings.json"),
                    "--account-id",
                    account_id,
                ],
            ),
        ),
        (
            "Generate ARN -> SSM parameter mappings",
            lambda: _run_script(
                "generate_ssm_arn_mappings.py",
                [
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "--input",
                    str(OUTPUT_DIR / "flow_module_lex_bedrock_mappings.json"),
                    "--output",
                    str(OUTPUT_DIR / "arn_ssm_mappings.json"),
                    "--connect-dir",
                    str(CONNECT_EXPORT_DIR),
                ],
            ),
        ),
    ]

    for name, func in steps:
        _run_step(name, func)

    # Replacement phase: work on a copy so originals remain untouched.
    _run_step("Prepare replacement copy of flow exports", _copy_exports_for_replacement)

    replace_args = [
        "--root",
        str(FLOW_REPLACED_DIR),
        "--mapping",
        str(OUTPUT_DIR / "arn_ssm_mappings.json"),
        "--version",
        ssm_version,
    ]
    if dry_run_replacements:
        replace_args.append("--dry-run")

    _run_step(
        "Replace ARNs with SSM dynamic references in copied exports",
        lambda: _run_script("replace_arns_with_ssm.py", replace_args),
    )
    
    _run_step(
        "Clean up unused Lambda functions",
        _cleanup_unused_lambdas,
    )
    
    _run_step(
        "Validate IAM exports",
        lambda: _run_script(
            "validate_iam_exports.py",
            [
                "--profile",
                profile,
                "--region",
                region,
            ],
        ),
    )

    print("\nAll steps completed successfully.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the full export + mapping + replacement pipeline."
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile for all export scripts (default: ocfo_test)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region for all export scripts (default: us-east-1)",
    )
    parser.add_argument(
        "--lex-version",
        default=None,
        help="Explicit Lex bot version to export (e.g., 1 or DRAFT). "
        "If omitted, version 1 is preferred, then DRAFT, then highest available.",
    )
    parser.add_argument(
        "--ssm-version",
        default="latest",
        help="Version/label to use in SSM dynamic refs (default: latest)",
    )
    parser.add_argument(
        "--dry-run-replacements",
        action="store_true",
        help="Run ARN replacements in dry-run mode against the copied exports.",
    )

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        run_pipeline(
            profile=args.profile,
            region=args.region,
            lex_version=args.lex_version,
            ssm_version=args.ssm_version,
            dry_run_replacements=args.dry_run_replacements,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"\nPipeline failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
