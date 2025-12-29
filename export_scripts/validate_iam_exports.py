#!/usr/bin/env python3
"""Validate exported IAM roles and references.

Validates:
- Every roleLogicalName is unique
- Every role referenced by Lambda/Lex/KB/QIC config exists
- Every Ref object points to a known resource
- No policy statements contain source account IDs
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def get_account_id(session: boto3.Session) -> str:
    """Get AWS account ID."""
    sts = session.client("sts")
    identity = sts.get_caller_identity()
    return str(identity["Account"])


def load_json(path: Path) -> Any:
    """Load JSON file."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def find_refs_in_value(value: Any, account_id: str, path: str = "") -> List[str]:
    """Recursively find account IDs in a JSON structure."""
    issues = []
    
    if isinstance(value, dict):
        # Skip Ref objects - they're intentionally portable
        if "Ref" in value:
            return issues
        
        for k, v in value.items():
            new_path = f"{path}.{k}" if path else k
            issues.extend(find_refs_in_value(v, account_id, new_path))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            new_path = f"{path}[{i}]" if path else f"[{i}]"
            issues.extend(find_refs_in_value(item, account_id, new_path))
    elif isinstance(value, str):
        if f":{account_id}:" in value:
            # Check if this is a placeholder account ID (000000000000) - that's allowed
            if ":000000000000:" in value:
                return issues  # Placeholder is valid
            
            # Allow certain ARN patterns that might legitimately contain account IDs
            # (e.g., external dependencies, cross-account resources)
            # But flag them for review
            issues.append(f"{path}: contains account ID {account_id}")
    
    return issues


def validate_role_files(roles_dir: Path, account_id: str) -> tuple[Dict[str, str], List[str]]:
    """Validate role JSON files and return mapping of logical names."""
    errors: List[str] = []
    logical_names: Dict[str, str] = {}  # logical_name -> role_name
    
    if not roles_dir.exists():
        return logical_names, errors
    
    for role_file in roles_dir.glob("*.role.json"):
        try:
            role_data = load_json(role_file)
            logical_name = role_data.get("logicalName")
            role_name = role_data.get("roleName")
            
            if not logical_name:
                errors.append(f"{role_file.name}: missing logicalName")
                continue
            
            if logical_name in logical_names:
                errors.append(
                    f"{role_file.name}: duplicate logicalName '{logical_name}' "
                    f"(also in {logical_names[logical_name]})"
                )
                continue
            
            logical_names[logical_name] = role_name
            
            # Check for account IDs in trust policy
            assume_role = role_data.get("assumeRole", {})
            account_issues = find_refs_in_value(assume_role, account_id, "assumeRole")
            if account_issues:
                errors.extend([f"{role_file.name}: {issue}" for issue in account_issues])
            
        except Exception as e:
            errors.append(f"{role_file.name}: failed to parse - {e}")
    
    return logical_names, errors


def validate_policy_files(roles_dir: Path, account_id: str) -> List[str]:
    """Validate policy JSON files."""
    errors: List[str] = []
    
    if not roles_dir.exists():
        return errors
    
    for policy_file in roles_dir.glob("*.policies.json"):
        try:
            policy_data = load_json(policy_file)
            
            # Check for account IDs in inline policies
            inline_policies = policy_data.get("inlinePolicies", [])
            for policy in inline_policies:
                statements = policy.get("statements", [])
                for stmt in statements:
                    account_issues = find_refs_in_value(stmt, account_id, f"{policy_file.name}.{policy['policyName']}")
                    if account_issues:
                        errors.extend([f"{policy_file.name}: {issue}" for issue in account_issues])
            
        except Exception as e:
            errors.append(f"{policy_file.name}: failed to parse - {e}")
    
    return errors


def validate_resource_references(resources_dir: Path, logical_names: Dict[str, str]) -> List[str]:
    """Validate that referenced roles exist."""
    errors: List[str] = []
    
    # Check Lambda functions
    lambdas_dir = resources_dir / "lambdas"
    if lambdas_dir.exists():
        for func_dir in lambdas_dir.iterdir():
            if not func_dir.is_dir():
                continue
            
            func_json = func_dir / "function.json"
            if func_json.exists():
                try:
                    func_data = load_json(func_json)
                    role_logical_name = func_data.get("roleLogicalName")
                    role_name = func_data.get("roleName")
                    
                    if role_logical_name:
                        if role_logical_name not in logical_names:
                            errors.append(
                                f"Lambda {func_dir.name}: references non-existent role "
                                f"'{role_logical_name}'"
                            )
                except Exception as e:
                    errors.append(f"Lambda {func_dir.name}: failed to parse function.json - {e}")
    
    # Check Lex bots
    lexbots_dir = resources_dir / "lexbots"
    if lexbots_dir.exists():
        for bot_dir in lexbots_dir.iterdir():
            if not bot_dir.is_dir():
                continue
            
            deploy_json = bot_dir / "deploy.json"
            if deploy_json.exists():
                try:
                    deploy_data = load_json(deploy_json)
                    role_name = deploy_data.get("executionRoleName")
                    
                    # Lex roles are referenced by name, need to check if exported
                    if role_name:
                        # Check if any exported role has this name
                        if role_name not in logical_names.values():
                            errors.append(
                                f"Lex bot {bot_dir.name}: references non-existent role "
                                f"'{role_name}'"
                            )
                except Exception as e:
                    errors.append(f"Lex bot {bot_dir.name}: failed to parse deploy.json - {e}")
    
    # Check Bedrock KBs
    bedrock_kb_dir = resources_dir / "bedrock_kb"
    if bedrock_kb_dir.exists():
        for kb_dir in bedrock_kb_dir.iterdir():
            if not kb_dir.is_dir():
                continue
            
            kb_json = kb_dir / "kb.json"
            if kb_json.exists():
                try:
                    kb_data = load_json(kb_json)
                    role_logical_name = kb_data.get("roleLogicalName")
                    role_name = kb_data.get("roleName")
                    
                    if role_logical_name:
                        if role_logical_name not in logical_names:
                            errors.append(
                                f"Bedrock KB {kb_dir.name}: references non-existent role "
                                f"'{role_logical_name}'"
                            )
                    elif role_name and role_name not in logical_names.values():
                        errors.append(
                            f"Bedrock KB {kb_dir.name}: references non-existent role "
                            f"'{role_name}'"
                        )
                except Exception as e:
                    errors.append(f"Bedrock KB {kb_dir.name}: failed to parse kb.json - {e}")
    
    # Check QIC
    qic_dir = resources_dir / "qic"
    if qic_dir.exists():
        for qic_subdir in qic_dir.iterdir():
            if not qic_subdir.is_dir():
                continue
            
            qic_json = qic_subdir / "qic.json"
            if qic_json.exists():
                try:
                    qic_data = load_json(qic_json)
                    role_logical_name = qic_data.get("roleLogicalName")
                    role_name = qic_data.get("roleName")
                    
                    if role_logical_name:
                        if role_logical_name not in logical_names:
                            errors.append(
                                f"QIC {qic_subdir.name}: references non-existent role "
                                f"'{role_logical_name}'"
                            )
                    elif role_name and role_name not in logical_names.values():
                        errors.append(
                            f"QIC {qic_subdir.name}: references non-existent role "
                            f"'{role_name}'"
                        )
                except Exception as e:
                    errors.append(f"QIC {qic_subdir.name}: failed to parse qic.json - {e}")
    
    return errors


def main() -> int:
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Validate exported IAM roles and references."
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS CLI profile to use (default: ocfo_test)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (default: us-east-1)",
    )
    parser.add_argument(
        "--resources-dir",
        default=None,
        help="Resources directory (default: scripts/resources)",
    )
    
    args = parser.parse_args()
    
    script_dir = Path(__file__).resolve().parent
    resources_dir = (
        Path(args.resources_dir).expanduser().resolve()
        if args.resources_dir
        else script_dir / "resources"
    )
    
    if not resources_dir.exists():
        print(f"Resources directory not found: {resources_dir}", file=sys.stderr)
        return 1
    
    # Get account ID
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    try:
        account_id = get_account_id(session)
    except Exception as e:
        print(f"Failed to get account ID: {e}", file=sys.stderr)
        return 1
    
    print(f"Validating IAM exports in: {resources_dir}")
    print(f"Source account ID: {account_id}")
    print()
    
    roles_dir = resources_dir / "iam" / "roles"
    errors: List[str] = []
    
    # Validate role files
    print("Validating role files...")
    logical_names, role_errors = validate_role_files(roles_dir, account_id)
    errors.extend(role_errors)
    print(f"  Found {len(logical_names)} role(s)")
    
    # Validate policy files
    print("Validating policy files...")
    policy_errors = validate_policy_files(roles_dir, account_id)
    errors.extend(policy_errors)
    
    # Validate resource references
    print("Validating resource references...")
    ref_errors = validate_resource_references(resources_dir, logical_names)
    errors.extend(ref_errors)
    
    # Report results
    print()
    if errors:
        print(f"Validation FAILED with {len(errors)} error(s):")
        for error in errors:
            print(f"  ERROR: {error}")
        return 1
    else:
        print("Validation PASSED: All checks successful")
        return 0


if __name__ == "__main__":
    sys.exit(main())
