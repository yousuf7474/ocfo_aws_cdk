#!/usr/bin/env python
"""Export AWS Lambda functions (config + code) similarly to export_lambdas.ps1.

- Uses AWS SDK for Python (boto3) instead of shelling out to aws CLI
- Lists all Lambda functions in the given profile/region
- Filters OUT functions whose names start with:
    AWSAccelerator*, CloudGuard*, aws-controltower*
- For each remaining function, saves:
    <FunctionName>_get-function.json  (full response from get_function)
    <FunctionName>.zip               (deployment package from Code.Location)
- Outputs are placed in scripts/resources/lambdas/<function_name>/ (relative to this file)
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import List, Dict, Any, Optional, Set

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from urllib.request import urlretrieve

# Import IAM role exporter
from iam_role_exporter import IAMRoleExporter


EXCLUDE_PREFIXES = (
    "AWSAccelerator",
    "CloudGuard",
    "aws-controltower",
)


def get_export_directory() -> Path:
    script_dir = Path(__file__).resolve().parent
    # Use resources/lambdas structure (best practice)
    export_dir = script_dir / "resources" / "lambdas"
    if export_dir.exists():
        shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True, exist_ok=True)
    return export_dir


def get_all_lambda_functions(profile_name: str, region: str) -> List[dict]:
    session = boto3.Session(profile_name=profile_name, region_name=region)
    client = session.client("lambda")

    paginator = client.get_paginator("list_functions")
    functions: List[dict] = []

    for page in paginator.paginate():
        functions.extend(page.get("Functions", []))

    return functions


def safe_filename(name: str) -> str:
    # Replace characters not allowed in Windows file names
    return "".join("_" if c in "\\/:*?\"<>|" else c for c in name)


def extract_role_name_from_arn(role_arn: str) -> str:
    """Extract the IAM role name from a role ARN."""
    return role_arn.split("/")[-1]


def extract_lambda_function_name(lambda_arn: str) -> str:
    """Extract Lambda function name from ARN."""
    # ARN format: arn:aws:lambda:region:account:function:function-name
    match = re.search(r":function:(.+?)(?::|$)", lambda_arn)
    return match.group(1) if match else lambda_arn.split(":")[-1]


def collect_used_lambda_arns(script_dir: Path) -> Set[str]:
    """
    Collect all Lambda ARNs that are used in Connect flows/modules and Lex bots.
    
    Returns a set of Lambda function names (not ARNs) that are actually used.
    """
    used_function_names: Set[str] = set()

    def _collect_from_connect_exports() -> None:
        """
        Collect Lambda function names from exported Connect resources.

        Connect CDK-format exports often reference Lambdas via:
          - top-level flow/module dependencies.lambdas: ["function-name", ...]
        rather than embedding Lambda ARNs directly in flow content.
        """
        connect_root = script_dir / "resources" / "connect" / "instances"
        if not connect_root.exists():
            return

        for env_dir in connect_root.iterdir():
            if not env_dir.is_dir():
                continue

            # inventory.json (if present) also has a list of lambda function names
            inv_path = env_dir / "inventory.json"
            if inv_path.exists():
                try:
                    inv = json.loads(inv_path.read_text(encoding="utf-8"))
                    for name in (inv.get("lambdas") or []):
                        if isinstance(name, str) and name.strip():
                            used_function_names.add(name.strip())
                except Exception as e:
                    print(f"WARNING: Failed reading {inv_path}: {e}", file=sys.stderr)

            # flows/*.json and modules/*.json contain a dependencies block
            for subdir in ("flows", "modules"):
                d = env_dir / subdir
                if not d.exists():
                    continue
                for p in d.glob("*.json"):
                    try:
                        doc = json.loads(p.read_text(encoding="utf-8"))
                        deps = doc.get("dependencies") or {}
                        for name in (deps.get("lambdas") or []):
                            if isinstance(name, str) and name.strip():
                                used_function_names.add(name.strip())
                    except Exception as e:
                        print(f"WARNING: Failed reading {p}: {e}", file=sys.stderr)
    
    # Read from flow_module_lex_bedrock_mappings.json
    mappings_file = script_dir / "output" / "flow_module_lex_bedrock_mappings.json"
    if mappings_file.exists():
        try:
            with mappings_file.open("r", encoding="utf-8") as f:
                mappings_data = json.load(f)
            
            # Extract Lambda ARNs from flows and modules
            environments = mappings_data.get("environments", {}) or {}
            for env_name, env_data in environments.items():
                # From contact flows
                for flow in env_data.get("contact_flows", []) or []:
                    for lambda_arn in flow.get("lambda_arns", []) or []:
                        if lambda_arn:
                            fn_name = extract_lambda_function_name(lambda_arn)
                            used_function_names.add(fn_name)
                
                # From contact flow modules
                for module in env_data.get("contact_flow_modules", []) or []:
                    for lambda_arn in module.get("lambda_arns", []) or []:
                        if lambda_arn:
                            fn_name = extract_lambda_function_name(lambda_arn)
                            used_function_names.add(fn_name)
            
            # From lex_bots section
            lex_bots = mappings_data.get("lex_bots", {}) or {}
            for bot_id, bot_info in lex_bots.items():
                for lambda_arn in bot_info.get("lambda_arns", []) or []:
                    if lambda_arn:
                        fn_name = extract_lambda_function_name(lambda_arn)
                        used_function_names.add(fn_name)
        except Exception as e:
            print(f"WARNING: Failed to read flow_module_lex_bedrock_mappings.json: {e}", file=sys.stderr)

    # Always also collect from Connect exports (dependencies.lambdas + inventory.json)
    _collect_from_connect_exports()
    
    # Read from lex_code_hook_mappings.json
    lex_hooks_file = script_dir / "output" / "lex_code_hook_mappings.json"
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
                            used_function_names.add(fn_name)
            
            # Also check lambdas section
            lambdas_section = hooks_data.get("lambdas", {}) or {}
            for lambda_arn in lambdas_section.keys():
                if lambda_arn:
                    fn_name = extract_lambda_function_name(lambda_arn)
                    used_function_names.add(fn_name)
        except Exception as e:
            print(f"WARNING: Failed to read lex_code_hook_mappings.json: {e}", file=sys.stderr)
    
    return used_function_names


def create_function_json(
    function_dir: Path,
    function_name: str,
    configuration: Dict[str, Any],
    role_logical_name: Optional[str],
) -> None:
    """
    Create function.json with deployment configuration (not full IAM policies).
    
    This file contains deployment configuration that CDK will use, including:
    - Function name, runtime, handler
    - Timeout, memory size
    - VPC configuration
    - Environment variables
    - Role logical name (reference, not full policy)
    """
    func_config = {
        "functionName": function_name,
        "runtime": configuration.get("Runtime", "python3.12"),
        "handler": configuration.get("Handler", "lambda_function.lambda_handler"),
        "timeout": configuration.get("Timeout", 30),
        "memorySize": configuration.get("MemorySize", 512),
    }
    
    # Check for VPC configuration
    vpc_config = configuration.get("VpcConfig")
    if vpc_config and vpc_config.get("VpcId"):
        func_config["vpcEnabled"] = True
    else:
        func_config["vpcEnabled"] = False
    
    # Environment variables
    env_vars = configuration.get("Environment", {}).get("Variables", {})
    if env_vars:
        func_config["environment"] = env_vars
    
    # Role logical name (reference only, CDK will create the role)
    if role_logical_name:
        func_config["roleLogicalName"] = role_logical_name
    
    function_json_path = function_dir / "function.json"
    with function_json_path.open("w", encoding="utf-8") as f:
        json.dump(func_config, f, indent=2)
    
    print(f"  Created function.json at: {function_json_path}")


def get_account_id(session: boto3.Session) -> str:
    """Get AWS account ID."""
    sts = session.client("sts")
    identity = sts.get_caller_identity()
    return str(identity["Account"])


def export_lambda_function(
    function_name: str,
    lambda_client,
    iam_exporter: IAMRoleExporter,
    export_dir: Path,
) -> None:
    """
    Export Lambda function in the recommended format:
    - resources/lambdas/<function_name>/src/ (all Python code & folders)
    - resources/lambdas/<function_name>/requirements.txt (generated separately)
    - resources/lambdas/<function_name>/function.json (deployment config)
    """
    safe_name = safe_filename(function_name)
    print(f"Exporting Lambda function: {function_name}")

    try:
        resp = lambda_client.get_function(FunctionName=function_name)
    except (BotoCoreError, ClientError) as e:
        print(f"  Failed to get function '{function_name}': {e}", file=sys.stderr)
        return

    # Create function-specific directory
    function_dir = export_dir / safe_name
    function_dir.mkdir(parents=True, exist_ok=True)
    src_dir = function_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)

    configuration = resp.get("Configuration", {})
    role_arn = configuration.get("Role")

    # Persist the get_function response for downstream mapping (ARNs, runtime, handler, etc.)
    # (This matches the script docstring and helps generate ARN->SSM mappings without re-calling AWS.)
    try:
        get_fn_path = function_dir / "get-function.json"
        with get_fn_path.open("w", encoding="utf-8") as f:
            json.dump(resp, f, indent=2)
    except Exception as e:
        print(f"  WARNING: Failed to write get-function.json for '{function_name}': {e}", file=sys.stderr)
    
    # Export IAM role if present
    role_logical_name = None
    if role_arn:
        role_logical_name = iam_exporter.export_role(
            role_arn=role_arn,
            component_type="lambda",
            resource_mappings={},  # Can be enhanced with DynamoDB/S3 mappings
        )

    # Download and extract code
    code = resp.get("Code", {})
    location = code.get("Location")
    if not location:
        print(f"  No Code.Location URL for '{function_name}'. Skipping code download.")
        # Still create function.json even without code
        create_function_json(function_dir, function_name, configuration, role_arn)
        return

    # Download zip to temporary location
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_zip:
        tmp_zip_path = tmp_zip.name
    
    try:
        print(f"  Downloading deployment package...")
        urlretrieve(location, tmp_zip_path)
        
        # Extract zip contents to src/ directory
        print(f"  Extracting code to: {src_dir}")
        with zipfile.ZipFile(tmp_zip_path, "r") as zf:
            zf.extractall(src_dir)
        
        print(f"  Extracted code to src/ directory")
    except Exception as e:  # noqa: BLE001
        print(f"  Failed to download/extract deployment package for '{function_name}': {e}", file=sys.stderr)
        return
    finally:
        # Clean up temporary zip file
        try:
            os.unlink(tmp_zip_path)
        except Exception:
            pass

    # Create function.json with deployment configuration
    create_function_json(function_dir, function_name, configuration, role_logical_name)
    
    if role_logical_name:
        print(f"  IAM role exported with logical name: {role_logical_name}")
    else:
        print("  No roleArn found for this function.")


def cleanup_unused_lambdas(export_dir: Path, used_function_names: Set[str]) -> None:
    """Remove Lambda function directories that are not in the used set."""
    if not export_dir.exists():
        return
    
    removed_count = 0
    for function_dir in export_dir.iterdir():
        if not function_dir.is_dir():
            continue
        
        function_name = function_dir.name
        # Check if this function is in the used set
        if function_name not in used_function_names:
            print(f"  Removing unused Lambda: {function_name}")
            try:
                shutil.rmtree(function_dir)
                removed_count += 1
            except Exception as e:
                print(f"  WARNING: Failed to remove {function_dir}: {e}", file=sys.stderr)
    
    if removed_count > 0:
        print(f"\nRemoved {removed_count} unused Lambda function(s) from export directory.")


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export AWS Lambda functions (config + code).")
    parser.add_argument("--profile", dest="profile_name", default="ocfo_test", help="AWS shared credentials profile name")
    parser.add_argument("--region", dest="region", default="us-east-1", help="AWS region")
    parser.add_argument(
        "--filter-unused",
        action="store_true",
        help="Only export Lambda functions used in Connect flows or Lex bots (requires mappings files)",
    )

    args = parser.parse_args(argv)
    profile_name: str = args.profile_name
    region: str = args.region

    print(f"Using AWS profile '{profile_name}' in region '{region}'.")

    # Shared session/clients for the run
    session = boto3.Session(profile_name=profile_name, region_name=region)
    lambda_client = session.client("lambda")
    iam_client = session.client("iam")
    
    # Get account ID and set up IAM exporter
    account_id = get_account_id(session)
    script_dir = Path(__file__).resolve().parent
    resources_dir = script_dir / "resources"
    iam_exporter = IAMRoleExporter(iam_client, resources_dir, account_id)

    # Collect used Lambda function names if filtering is enabled
    used_function_names: Set[str] = set()
    if args.filter_unused:
        print("Collecting Lambda functions used in Connect flows and Lex bots...")
        used_function_names = collect_used_lambda_arns(script_dir)
        print(f"Found {len(used_function_names)} Lambda function(s) used in Connect/Lex:")
        for fn_name in sorted(used_function_names):
            print(f"  - {fn_name}")

    try:
        functions = get_all_lambda_functions(profile_name, region)
    except (BotoCoreError, ClientError) as e:
        print(f"Error retrieving Lambda functions: {e}", file=sys.stderr)
        return 1

    if not functions:
        print(f"No Lambda functions found in region '{region}' for profile '{profile_name}'.")
        return 0

    print(f"Found {len(functions)} function(s) before filtering.")

    # Filter by exclude prefixes
    filtered = [
        fn
        for fn in functions
        if not any(fn.get("FunctionName", "").startswith(prefix) for prefix in EXCLUDE_PREFIXES)
    ]

    # Filter by used functions if enabled
    if args.filter_unused and used_function_names:
        filtered = [
            fn
            for fn in filtered
            if fn.get("FunctionName") in used_function_names
        ]
        print(f"Filtered to {len(filtered)} function(s) used in Connect/Lex (after exclusions).")
    else:
        print(f"Exporting {len(filtered)} function(s) after filtering (exclusions only).")

    if not filtered:
        print("No Lambda functions matched the filter criteria.")
        # Still clean up unused lambdas if filtering is enabled
        if args.filter_unused:
            export_dir = get_export_directory()
            cleanup_unused_lambdas(export_dir, used_function_names)
        return 0

    export_dir = get_export_directory()

    for fn in filtered:
        name = fn.get("FunctionName")
        if not name:
            continue
        print()
        export_lambda_function(name, lambda_client, iam_exporter, export_dir)

    # Clean up any unused lambdas that might have been exported previously
    if args.filter_unused:
        print()
        print("Cleaning up unused Lambda functions...")
        cleanup_unused_lambdas(export_dir, used_function_names)

    print()
    print(f"Lambda export complete. Files are located in: {export_dir}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
