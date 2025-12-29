import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import boto3
from iam_role_exporter import IAMRoleExporter


def run(cmd: List[str], timeout: int = 120) -> subprocess.CompletedProcess:
    """
    Run a command and return the CompletedProcess, without exiting on failure.
    
    Args:
        cmd: Command to run
        timeout: Timeout in seconds (default: 120)
    
    Raises:
        subprocess.TimeoutExpired: If the command times out
    """
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)


def ensure_aws_cli_v2() -> str:
    """
    Ensure that AWS CLI v2 is available.

    On Windows, we first try well-known AWS CLI v2 install paths (and an optional
    AWS_CLI_V2_PATH env var) before falling back to whatever 'aws' is on PATH.

    Returns the full path to the aws executable.
    """
    candidates: List[str] = []

    # 1) Explicit override via env var
    env_path = os.environ.get("AWS_CLI_V2_PATH")
    if env_path:
        candidates.append(env_path)

    # 2) Typical Windows install locations
    candidates.extend(
        [
            r"C:\Program Files\Amazon\AWSCLIV2\aws.exe",
            r"C:\Program Files (x86)\Amazon\AWSCLIV2\aws.exe",
        ]
    )

    # 3) Whatever is on PATH
    path_aws = shutil.which("aws")
    if path_aws:
        candidates.append(path_aws)

    checked: List[str] = []

    for aws_path in candidates:
        if not aws_path:
            continue
        if not os.path.exists(aws_path):
            checked.append(f"{aws_path} (not found)")
            continue

        proc = run([aws_path, "--version"])
        version_output = (proc.stdout or proc.stderr or "").strip()
        checked.append(f"{aws_path} => {version_output}")

        m = re.search(r"aws-cli/(\d+)\.", version_output)
        if not m:
            continue
        major = int(m.group(1))
        if major >= 2:
            print(f"Using AWS CLI at: {aws_path}")
            print(f"AWS CLI version: {version_output}")
            return aws_path

    # If we get here, we didn't find a v2 CLI
    print(
        "ERROR: AWS CLI v2 not found. This script requires AWS CLI v2.x for 'lexv2-models' commands.\n"
        "Checked the following locations:\n  " + "\n  ".join(checked)
        + "\n\nInstall AWS CLI v2 for Windows and/or set AWS_CLI_V2_PATH to its aws.exe path.",
        file=sys.stderr,
    )
    sys.exit(1)


def invoke_aws_cli_json(args: List[str], timeout: int = 120, retries: int = 2) -> Optional[Dict[str, Any]]:
    """
    Call `aws` with the provided args and parse JSON output.
    
    Includes retry logic for transient failures and timeout handling.

    Args:
        args: AWS CLI arguments (without 'aws' prefix)
        timeout: Timeout in seconds (default: 120)
        retries: Number of retries for transient failures (default: 2)

    Raises RuntimeError on non‑zero exit code or timeout.
    """
    cmd = ["aws"] + args
    
    last_error = None
    for attempt in range(retries + 1):
        try:
            proc = run(cmd, timeout=timeout)
            
            if proc.returncode != 0:
                msg = (
                    f"AWS CLI command failed (exit code {proc.returncode}): "
                    f"{' '.join(cmd)}\n{proc.stderr.strip() or proc.stdout.strip()}"
                )
                # Retry on certain error codes (5xx errors, throttling, etc.)
                if attempt < retries and (
                    "Throttling" in proc.stderr or 
                    "ServiceUnavailable" in proc.stderr or
                    "503" in proc.stderr or
                    "500" in proc.stderr
                ):
                    wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                    print(f"  Retrying after {wait_time}s (attempt {attempt + 1}/{retries + 1})...")
                    time.sleep(wait_time)
                    continue
                raise RuntimeError(msg)

            output = proc.stdout.strip()
            if not output:
                return None
            return json.loads(output)
            
        except subprocess.TimeoutExpired as e:
            last_error = e
            if attempt < retries:
                wait_time = 2 ** attempt
                print(f"  Command timed out. Retrying after {wait_time}s (attempt {attempt + 1}/{retries + 1})...")
                time.sleep(wait_time)
                continue
            else:
                msg = (
                    f"AWS CLI command timed out after {timeout}s: "
                    f"{' '.join(cmd)}"
                )
                raise RuntimeError(msg) from e
        except json.JSONDecodeError as e:
            # Don't retry JSON decode errors
            msg = (
                f"Failed to parse JSON output from AWS CLI: "
                f"{' '.join(cmd)}\n{proc.stdout[:200] if 'proc' in locals() else 'No output'}"
            )
            raise RuntimeError(msg) from e
    
    # Should never reach here, but just in case
    if last_error:
        raise RuntimeError(f"AWS CLI command failed after {retries + 1} attempts") from last_error
    return None


def get_all_lex_bots(profile: str, region: str) -> List[Dict[str, Any]]:
    """Return a list of all Lex V2 bots in the given profile/region."""
    bots: List[Dict[str, Any]] = []
    next_token: Optional[str] = None

    while True:
        args = [
            "lexv2-models",
            "list-bots",
            "--max-results",
            "100",
            "--profile",
            profile,
            "--region",
            region,
        ]
        if next_token:
            args += ["--next-token", next_token]

        resp = invoke_aws_cli_json(args) or {}
        bots.extend(resp.get("botSummaries", []))
        next_token = resp.get("nextToken")
        if not next_token:
            break

    return bots


def pick_bot_version(bot_id: str, profile: str, region: str) -> Optional[str]:
    """Prefer version '1'; if missing, use 'DRAFT'; else highest available."""
    versions: List[Dict[str, Any]] = []
    next_token: Optional[str] = None

    while True:
        args = [
            "lexv2-models",
            "list-bot-versions",
            "--bot-id",
            bot_id,
            "--max-results",
            "100",
            "--profile",
            profile,
            "--region",
            region,
        ]
        if next_token:
            args += ["--next-token", next_token]

        resp = invoke_aws_cli_json(args) or {}
        versions.extend(resp.get("botVersionSummaries", []))
        next_token = resp.get("nextToken")
        if not next_token:
            break

    if not versions:
        return None

    version_strings = {v.get("botVersion") for v in versions if v.get("botVersion")}

    if "1" in version_strings:
        return "1"
    if "DRAFT" in version_strings:
        return "DRAFT"

    # Fallback: highest botVersion string
    latest = sorted(version_strings, reverse=True)[0]
    return latest


def describe_lex_bot(bot_id: str, profile: str, region: str) -> Dict[str, Any]:
    """Return full bot details from lexv2-models describe-bot."""
    resp = invoke_aws_cli_json(
        [
            "lexv2-models",
            "describe-bot",
            "--bot-id",
            bot_id,
            "--profile",
            profile,
            "--region",
            region,
        ]
    )
    return resp or {}


def extract_role_name_from_arn(role_arn: str) -> str:
    """
    Extract the IAM role name from a role ARN.

    Examples:
      arn:aws:iam::123456789012:role/MyRole          -> MyRole
      arn:aws:iam::123456789012:role/path/to/MyRole  -> MyRole
    """
    return role_arn.split("/")[-1]


def export_iam_for_bot(
    bot_name: str,
    bot_version: str,
    role_arn: str,
    profile: str,
    export_dir: Path,
) -> None:
    """
    Export the IAM role and its attached/inline policies associated with a Lex bot.

    Writes a JSON file named <BotName>_iam.json into export_dir.
    """
    safe_bot_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", bot_name)
    role_name = extract_role_name_from_arn(role_arn)

    print(f"  Exporting IAM role and policies for bot '{bot_name}' (roleArn={role_arn})...")

    # Get role details
    role_resp = invoke_aws_cli_json(
        [
            "iam",
            "get-role",
            "--role-name",
            role_name,
            "--profile",
            profile,
        ]
    ) or {}
    role = role_resp.get("Role")

    # Get attached managed policies
    attached_resp = invoke_aws_cli_json(
        [
            "iam",
            "list-attached-role-policies",
            "--role-name",
            role_name,
            "--profile",
            profile,
        ]
    ) or {}
    attached_policies_meta = attached_resp.get("AttachedPolicies", [])

    attached_policies: List[Dict[str, Any]] = []
    for p in attached_policies_meta:
        policy_arn = p.get("PolicyArn")
        policy_name = p.get("PolicyName")
        if not policy_arn:
            continue

        policy_info = invoke_aws_cli_json(
            [
                "iam",
                "get-policy",
                "--policy-arn",
                policy_arn,
                "--profile",
                profile,
            ]
        ) or {}
        policy_meta = policy_info.get("Policy") or {}
        default_version_id = policy_meta.get("DefaultVersionId")

        policy_document = None
        if default_version_id:
            version_info = invoke_aws_cli_json(
                [
                    "iam",
                    "get-policy-version",
                    "--policy-arn",
                    policy_arn,
                    "--version-id",
                    default_version_id,
                    "--profile",
                    profile,
                ]
            ) or {}
            policy_document = (
                (version_info.get("PolicyVersion") or {}).get("Document") or None
            )

        attached_policies.append(
            {
                "summary": p,
                "metadata": policy_meta,
                "document": policy_document,
            }
        )

    # Get inline policies
    inline_list_resp = invoke_aws_cli_json(
        [
            "iam",
            "list-role-policies",
            "--role-name",
            role_name,
            "--profile",
            profile,
        ]
    ) or {}
    inline_policy_names = inline_list_resp.get("PolicyNames", [])

    inline_policies: List[Dict[str, Any]] = []
    for name in inline_policy_names:
        pol = invoke_aws_cli_json(
            [
                "iam",
                "get-role-policy",
                "--role-name",
                role_name,
                "--policy-name",
                name,
                "--profile",
                profile,
            ]
        ) or {}
        inline_policies.append(pol)

    result = {
        "roleArn": role_arn,
        "roleName": role_name,
        "role": role,
        "attachedPolicies": attached_policies,
        "inlinePolicies": inline_policies,
    }

    iam_path = export_dir / f"{safe_bot_name}_iam.json"
    # Ensure the directory exists (export_dir may be a nested LexJson folder)
    iam_path.parent.mkdir(parents=True, exist_ok=True)
    with iam_path.open("w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)

    print(f"  Saved IAM role/policy export to: {iam_path}")


def ensure_aws_manifest_format(export_root: Path) -> None:
    """
    Ensure Manifest.json is in the EXACT AWS format required for Lex V2 import.
    
    AWS Lex V2 import expects EXACTLY this format (no extra whitespace):
    {"metaData":{"schemaVersion":"1","fileFormat":"LexJson","resourceType":"BOT"}}
    
    This function ALWAYS writes the correct format, overwriting any existing file.
    """
    manifest_path = export_root / "Manifest.json"
    
    # Always write the exact AWS format - no indent, no spaces
    # This matches exactly what AWS produces when exporting a bot
    aws_manifest = {
        "metaData": {
            "schemaVersion": "1",
            "fileFormat": "LexJson",
            "resourceType": "BOT"
        }
    }
    with manifest_path.open("w", encoding="utf-8") as f:
        # Use separators to remove extra whitespace, matching AWS export format
        json.dump(aws_manifest, f, separators=(',', ':'))
    print(f"  Created/Updated Manifest.json with AWS import format")


def get_account_id(profile: str, region: str) -> str:
    """Get AWS account ID."""
    session = boto3.Session(profile_name=profile, region_name=region)
    sts = session.client("sts")
    identity = sts.get_caller_identity()
    return str(identity["Account"])


def create_deploy_json(
    bot_dir: Path,
    bot_name: str,
    bot_id: str | None,
    bot_version: str | None,
    role_logical_name: str | None,
    expanded_dir: Path,
) -> None:
    """
    Create deploy.json with bot configuration and references (not full IAM policies).
    
    This file contains deployment configuration that CDK will use, including:
    - Bot name and locale
    - Alias configuration
    - Lambda code hook references
    - Execution role name (reference, not full policy)
    """
    # Extract locale from expanded export if available
    locale = "en_US"  # default
    bot_locales_dir = expanded_dir / "BotLocales"
    if bot_locales_dir.exists():
        locales = [d.name for d in bot_locales_dir.iterdir() if d.is_dir()]
        if locales:
            locale = locales[0]  # Use first locale found
    
    # Build deploy.json configuration
    # Note: lambdaCodeHooks should be manually configured per bot as it requires
    # mapping intent names to Lambda function names (which may differ from ARNs)
    deploy_config = {
        "botName": bot_name,
        "locale": locale,
        "createAlias": True,
        "aliasName": "dev",  # Default, can be overridden per environment
    }
    
    if role_logical_name:
        deploy_config["roleLogicalName"] = role_logical_name
    
    # lambdaCodeHooks can be added manually per bot if needed:
    # "lambdaCodeHooks": [
    #   {
    #     "intentName": "FallbackIntent",
    #     "functionName": "dc-oft-uproperty-letterid-validation"
    #   }
    # ]
    
    deploy_json_path = bot_dir / "deploy.json"
    with deploy_json_path.open("w", encoding="utf-8") as f:
        json.dump(deploy_config, f, indent=2)
    
    print(f"  Created deploy.json at: {deploy_json_path}")


def start_bot_export_and_download_json(
    bot_id: str,
    bot_name: str,
    bot_version: str,
    profile: str,
    region: str,
    export_dir: Path,
) -> Optional[Path]:
    """
    Create an export for the given bot and save it in the recommended format:
    - resources/lexbots/<bot_name>/export.zip (authoritative artifact)
    - resources/lexbots/<bot_name>/expanded/ (human-readable, diffable)
    
    Returns the path to the bot's directory (resources/lexbots/<bot_name>)
    or None on failure.
    """
    safe_bot_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", bot_name)
    
    # Create bot-specific directory: resources/lexbots/<bot_name>/
    bot_dir = export_dir / safe_bot_name
    bot_dir.mkdir(parents=True, exist_ok=True)
    
    # Paths for zip and expanded folder
    zip_path = bot_dir / "export.zip"
    expanded_dir = bot_dir / "expanded"

    print(f"  Starting export for bot '{bot_name}' (version {bot_version})...")

    resource_spec = f"botExportSpecification={{botId={bot_id},botVersion={bot_version}}}"

    export_resp = invoke_aws_cli_json(
        [
            "lexv2-models",
            "create-export",
            "--resource-specification",
            resource_spec,
            "--file-format",
            "LexJson",
            "--profile",
            profile,
            "--region",
            region,
        ]
    ) or {}

    export_id = export_resp.get("exportId")
    if not export_id:
        print(f"  Failed to start export for bot '{bot_name}': no exportId returned", file=sys.stderr)
        return None

    print(f"  Export started with exportId: {export_id}")

    # Poll until exportStatus != InProgress
    status: Dict[str, Any]
    while True:
        time.sleep(5)
        status = invoke_aws_cli_json(
            [
                "lexv2-models",
                "describe-export",
                "--export-id",
                export_id,
                "--profile",
                profile,
                "--region",
                region,
            ]
        ) or {}
        export_status = status.get("exportStatus")
        print(f"    Export status: {export_status}")
        if export_status != "InProgress":
            break

    if status.get("exportStatus") != "Completed":
        print(
            f"  Export for bot '{bot_name}' failed with status: {status.get('exportStatus')}",
            file=sys.stderr,
        )
        return None

    download_url = status.get("downloadUrl")
    if not download_url:
        print(f"  No downloadUrl returned for bot '{bot_name}'.", file=sys.stderr)
        return None

    print(f"  Downloading export ZIP to: {zip_path}")
    try:
        import urllib.request

        with urllib.request.urlopen(download_url) as resp, open(zip_path, "wb") as f:
            f.write(resp.read())
    except Exception as e:
        print(f"  Failed to download export ZIP for bot '{bot_name}': {e}", file=sys.stderr)
        return None

    print(f"  Saved authoritative export.zip to: {zip_path}")

    # Extract to expanded/ subdirectory
    expanded_dir.mkdir(parents=True, exist_ok=True)
    export_root: Optional[Path] = None
    extracted_root_dir_name: Optional[str] = None
    
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            namelist = [n for n in zf.namelist() if n and not n.endswith("/")]
            # Prefer a real top-level folder (entries that have a '/')
            folder_roots = sorted({n.split("/")[0] for n in namelist if "/" in n})
            root_dir_name = None
            if folder_roots:
                # Prefer a folder name that looks like a LexJson export, otherwise first
                for candidate in folder_roots:
                    if "LexJson" in candidate:
                        root_dir_name = candidate
                        break
                if root_dir_name is None:
                    root_dir_name = folder_roots[0]

            if root_dir_name:
                extracted_root_dir_name = root_dir_name
                export_root = expanded_dir / root_dir_name

            zf.extractall(expanded_dir)
    except Exception as e:
        print(f"  Failed to extract ZIP for bot '{bot_name}': {e}", file=sys.stderr)
        return None

    # Verify the extracted folder actually exists
    if export_root and not export_root.exists():
        # Try to find the actual extracted folder
        if extracted_root_dir_name:
            print(f"  Warning: Expected folder '{extracted_root_dir_name}' not found after extraction")
        # List what was actually extracted
        extracted_dirs = [d for d in expanded_dir.iterdir() if d.is_dir()]
        if extracted_dirs:
            print(f"  Found extracted directories: {[d.name for d in extracted_dirs]}")
            # Use the first directory found
            export_root = extracted_dirs[0]
        else:
            print(f"  Warning: No directories found after extraction")
            export_root = None

    # If we have a nested folder structure, flatten it to expanded/
    if export_root and export_root.exists() and export_root != expanded_dir:
        # Move contents from nested folder to expanded/
        for item in export_root.iterdir():
            target = expanded_dir / item.name
            if target.exists():
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            shutil.move(str(item), str(target))
        
        # Remove the now-empty nested folder
        try:
            export_root.rmdir()
        except Exception:
            pass
        
        export_root = expanded_dir
    
    if export_root and export_root.exists():
        print(f"  Extracted LexJson export to: {export_root}")
    else:
        print(f"  Warning: Could not determine expanded export location")
        export_root = expanded_dir

    return bot_dir


def fix_existing_exports(export_dir: Path) -> None:
    """
    Fix Manifest.json files in all existing bot export directories.
    
    This updates the Manifest.json to the correct AWS import format without
    re-downloading the bots from AWS.
    """
    if not export_dir.exists():
        print(f"Export directory does not exist: {export_dir}")
        return
    
    bot_dirs = [d for d in export_dir.iterdir() if d.is_dir() and (d / "Bot.json").exists()]
    
    if not bot_dirs:
        print(f"No bot export directories found in: {export_dir}")
        return
    
    print(f"Found {len(bot_dirs)} bot export directories to fix")
    
    for bot_dir in sorted(bot_dirs):
        bot_name = bot_dir.name
        print(f"\nFixing: {bot_name}")
        
        # Fix Manifest.json
        ensure_aws_manifest_format(bot_dir)
        
        # If there's an old-format Manifest.json with our metadata, migrate it
        manifest_path = bot_dir / "Manifest.json"
        metadata_path = bot_dir / "_bot_metadata.json"
        
        # Check if we need to extract metadata from old Manifest.json
        if not metadata_path.exists():
            try:
                # The old Manifest.json might have been overwritten, but we can
                # extract metadata from Bot.json
                bot_json_path = bot_dir / "Bot.json"
                if bot_json_path.exists():
                    with bot_json_path.open("r", encoding="utf-8") as f:
                        bot_data = json.load(f)
                    
                    metadata = {
                        "botName": bot_data.get("name"),
                        "botId": bot_data.get("identifier"),
                        "botVersion": bot_data.get("version"),
                        "roleArn": None,  # Not available in Bot.json
                    }
                    
                    # Look for IAM file to get roleArn
                    for f in bot_dir.iterdir():
                        if f.name.endswith("_iam.json"):
                            try:
                                with f.open("r", encoding="utf-8") as iam_f:
                                    iam_data = json.load(iam_f)
                                metadata["roleArn"] = iam_data.get("roleArn")
                                break
                            except Exception:
                                pass
                    
                    with metadata_path.open("w", encoding="utf-8") as f:
                        json.dump(metadata, f, indent=2)
                    print(f"  Created _bot_metadata.json")
            except Exception as e:
                print(f"  Warning: Could not create _bot_metadata.json: {e}")
    
    print(f"\nFixed {len(bot_dirs)} bot export directories")


def main(iam_exporter: Optional[IAMRoleExporter] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Export all Amazon Lex V2 bots (latest version) to JSON using AWS CLI v2."
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS CLI profile to use (default: ocfo_test)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region to use (default: us-east-1)",
    )
    parser.add_argument(
        "--lex-version",
        dest="lex_version",
        default=None,
        help="Explicit Lex bot version to export (e.g., 1 or DRAFT). "
        "If omitted, version 1 is preferred, then DRAFT, then highest available.",
    )
    parser.add_argument(
        "--fix-manifests",
        action="store_true",
        help="Fix Manifest.json files in existing exports to use correct AWS format. "
        "Does not re-download bots from AWS.",
    )

    args = parser.parse_args()
    
    # Handle --fix-manifests mode
    if args.fix_manifests:
        script_dir = Path(__file__).resolve().parent
        # Check both old and new locations
        old_export_dir = script_dir / "lexbot_exports"
        new_export_dir = script_dir / "resources" / "lexbots"
        
        if new_export_dir.exists():
            # Fix exports in new structure (expanded/ subdirectories)
            for bot_dir in new_export_dir.iterdir():
                if bot_dir.is_dir():
                    expanded_dir = bot_dir / "expanded"
                    if expanded_dir.exists():
                        # Check for nested folder
                        dirs_in_expanded = [d for d in expanded_dir.iterdir() if d.is_dir()]
                        if dirs_in_expanded and not (expanded_dir / "Bot.json").exists():
                            fix_existing_exports(expanded_dir)
                        else:
                            fix_existing_exports(expanded_dir)
        elif old_export_dir.exists():
            fix_existing_exports(old_export_dir)
        else:
            print("No export directories found to fix.")
        return
    profile: str = args.profile
    region: str = args.region
    forced_version: str | None = args.lex_version

    print(f"Using AWS profile '{profile}' in region '{region}'.")

    # Make sure aws CLI v2 is available (and log its path/version)
    ensure_aws_cli_v2()

    script_dir = Path(__file__).resolve().parent
    # Use resources/lexbots structure (best practice)
    export_dir = script_dir / "resources" / "lexbots"
    if export_dir.exists():
        shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True, exist_ok=True)
    print(f"Export directory: {export_dir}")
    
    # Set up IAM exporter (reused for all bots) if not provided
    if iam_exporter is None:
        session = boto3.Session(profile_name=profile, region_name=region)
        iam_client = session.client("iam")
        account_id = get_account_id(profile, region)
        resources_dir = script_dir / "resources"
        iam_exporter = IAMRoleExporter(iam_client, resources_dir, account_id)

    print("Retrieving Lex bots...")
    try:
        bots = get_all_lex_bots(profile, region)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    if not bots:
        print(f"No Lex bots found in region '{region}' for profile '{profile}'.")
        return

    print(f"Found {len(bots)} bot(s).")

    for bot in bots:
        bot_id = bot.get("botId")
        bot_name = bot.get("botName") or bot_id or "unknown-bot"

        print()
        print(f"Processing bot: {bot_name} ({bot_id})")

        # Describe bot to discover IAM role
        try:
            bot_details = describe_lex_bot(bot_id, profile, region)
        except RuntimeError as e:
            print(f"  Failed to describe bot '{bot_name}': {e}", file=sys.stderr)
            bot_details = {}
        role_arn = bot_details.get("roleArn")

        try:
            latest_version = forced_version or pick_bot_version(bot_id, profile, region)
        except RuntimeError as e:
            print(f"  Failed to list versions for bot '{bot_name}': {e}", file=sys.stderr)
            continue

        if not latest_version:
            print(f"  No versions found for bot '{bot_name}'. Skipping.")
            continue

        print(f"  Selected version for export: {latest_version}")

        bot_dir: Optional[Path] = None
        try:
            bot_dir = start_bot_export_and_download_json(
                bot_id=bot_id,
                bot_name=bot_name,
                bot_version=latest_version,
                profile=profile,
                region=region,
                export_dir=export_dir,
            )
        except RuntimeError as e:
            print(f"  Export failed for bot '{bot_name}': {e}", file=sys.stderr)
            continue

        if not bot_dir:
            print(f"  Failed to export bot '{bot_name}'. Skipping.", file=sys.stderr)
            continue

        # Get the expanded directory path
        expanded_dir = bot_dir / "expanded"
        
        # Find the actual export root (may be nested in expanded/)
        export_root = expanded_dir
        if expanded_dir.exists():
            # Check if there's a nested folder (from zip extraction)
            dirs_in_expanded = [d for d in expanded_dir.iterdir() if d.is_dir()]
            files_in_expanded = [f for f in expanded_dir.iterdir() if f.is_file()]
            
            # If we have directories but no Bot.json at root, use the first directory
            if dirs_in_expanded and not (expanded_dir / "Bot.json").exists():
                export_root = dirs_in_expanded[0]
            elif files_in_expanded and (expanded_dir / "Bot.json").exists():
                export_root = expanded_dir

        # Ensure Manifest.json is in correct AWS format for import
        if export_root and export_root.exists():
            ensure_aws_manifest_format(export_root)
        
        # Export IAM role if present
        role_logical_name = None
        if role_arn:
            role_logical_name = iam_exporter.export_role(
                role_arn=role_arn,
                component_type="lex",
                resource_mappings={},
            )
        
        # Create deploy.json with configuration references (not full IAM policies)
        # CDK will handle IAM role creation, so we only store references
        create_deploy_json(
            bot_dir=bot_dir,
            bot_name=bot_name,
            bot_id=bot_id,
            bot_version=latest_version,
            role_logical_name=role_logical_name,
            expanded_dir=export_root,
        )
        
        if role_logical_name:
            print(f"  IAM role exported with logical name: {role_logical_name}")
        else:
            print("  No roleArn found for this bot.")

    print()
    print(f"Lex bot export complete. Files are located in: {export_dir}")


if __name__ == "__main__":
    main()


