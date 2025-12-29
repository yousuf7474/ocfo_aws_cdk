#!/usr/bin/env python3
"""Export VPC configurations from AWS resources.

Exports VPC configurations from Lambda functions and Lambda functions used by Lex bots.
Outputs to:
  resources/vpc_configs/lambda_vpc_configs.json
  resources/vpc_configs/lex_lambda_vpc_configs.json
  resources/vpc_configs/all_vpc_ids.json

This follows the same pattern as other export scripts, storing VPC configuration
details for CDK deployment.
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import boto3
from botocore.exceptions import BotoCoreError, ClientError


EXCLUDE_PREFIXES = (
    "AWSAccelerator",
    "CloudGuard",
    "aws-controltower",
)


def safe_filename(name: str) -> str:
    """Replace characters not allowed in Windows file names."""
    return "".join("_" if c in "\\/:*?\"<>|" else c for c in name)


def get_all_lambda_functions(lambda_client) -> List[Dict[str, Any]]:
    """Return a list of all Lambda functions."""
    functions: List[Dict[str, Any]] = []
    
    try:
        paginator = lambda_client.get_paginator("list_functions")
        for page in paginator.paginate():
            functions.extend(page.get("Functions", []))
    except Exception as e:
        print(f"Failed to list Lambda functions: {e}", file=sys.stderr)
        raise
    
    return functions


def extract_lambda_name_from_arn(lambda_arn: str) -> Optional[str]:
    """Extract Lambda function name from ARN."""
    # ARN format: arn:aws:lambda:region:account:function:function-name
    match = re.search(r":function:(.+?)(?::|$)", lambda_arn)
    return match.group(1) if match else None


def get_lambda_vpc_config(lambda_client, function_name: str) -> Optional[Dict[str, Any]]:
    """Get VPC configuration for a Lambda function."""
    try:
        resp = lambda_client.get_function_configuration(FunctionName=function_name)
        vpc_config = resp.get("VpcConfig")
        
        if not vpc_config or not vpc_config.get("VpcId"):
            return None
        
        return {
            "functionName": function_name,
            "vpcId": vpc_config.get("VpcId"),
            "subnetIds": vpc_config.get("SubnetIds", []),
            "securityGroupIds": vpc_config.get("SecurityGroupIds", []),
        }
    except (BotoCoreError, ClientError) as e:
        print(f"  Failed to get VPC config for '{function_name}': {e}", file=sys.stderr)
        return None


def get_all_lex_bots(lex_client) -> List[Dict[str, Any]]:
    """Return a list of all Lex V2 bots."""
    bots: List[Dict[str, Any]] = []
    next_token: Optional[str] = None
    
    try:
        while True:
            kwargs: Dict[str, Any] = {"maxResults": 100}
            if next_token:
                kwargs["nextToken"] = next_token
            
            resp = lex_client.list_bots(**kwargs)
            bots.extend(resp.get("botSummaries", []))
            
            next_token = resp.get("nextToken")
            if not next_token:
                break
    except Exception as e:
        print(f"Failed to list Lex bots: {e}", file=sys.stderr)
        raise
    
    return bots


def get_lex_bot_lambda_references(lex_client, bot_id: str) -> List[str]:
    """Get all Lambda ARNs referenced by a Lex bot through code hooks."""
    lambda_arns: List[str] = []
    next_token: Optional[str] = None
    
    try:
        # Get bot aliases with manual pagination
        while True:
            kwargs: Dict[str, Any] = {"botId": bot_id, "maxResults": 100}
            if next_token:
                kwargs["nextToken"] = next_token
            
            resp = lex_client.list_bot_aliases(**kwargs)
            aliases = resp.get("botAliasSummaries", [])
            
            for alias_summary in aliases:
                alias_id = alias_summary.get("botAliasId")
                if not alias_id:
                    continue
                
                # Get alias details
                try:
                    alias_resp = lex_client.describe_bot_alias(
                        botId=bot_id,
                        botAliasId=alias_id
                    )
                    locale_settings = alias_resp.get("botAliasLocaleSettings", {})
                    
                    # Extract Lambda ARNs from locale settings
                    for locale_id, locale_cfg in locale_settings.items():
                        code_hook = locale_cfg.get("codeHookSpecification", {}).get("lambdaCodeHook", {})
                        lambda_arn = code_hook.get("lambdaARN")
                        if lambda_arn:
                            lambda_arns.append(lambda_arn)
                except (BotoCoreError, ClientError) as e:
                    print(f"    Failed to get alias '{alias_id}' details: {e}", file=sys.stderr)
                    continue
            
            next_token = resp.get("nextToken")
            if not next_token:
                break
    except Exception as e:
        print(f"  Failed to get Lambda references for bot '{bot_id}': {e}", file=sys.stderr)
    
    return lambda_arns


def export_lambda_vpc_configs(
    lambda_client,
    export_dir: Path,
) -> Dict[str, Dict[str, Any]]:
    """Export VPC configurations from all Lambda functions.
    
    Returns a dictionary mapping function names to their VPC configs.
    """
    print("Retrieving Lambda functions...")
    
    try:
        functions = get_all_lambda_functions(lambda_client)
    except Exception as e:
        print(f"Error retrieving Lambda functions: {e}", file=sys.stderr)
        return {}
    
    if not functions:
        print("No Lambda functions found.")
        return {}
    
    print(f"Found {len(functions)} function(s) before filtering.")
    
    # Filter out excluded prefixes
    filtered = [
        fn
        for fn in functions
        if not any(fn.get("FunctionName", "").startswith(prefix) for prefix in EXCLUDE_PREFIXES)
    ]
    
    print(f"Processing {len(filtered)} function(s) after filtering.")
    
    vpc_configs: List[Dict[str, Any]] = []
    vpc_config_map: Dict[str, Dict[str, Any]] = {}
    
    for fn in filtered:
        function_name = fn.get("FunctionName")
        if not function_name:
            continue
        
        print(f"  Checking VPC config for: {function_name}")
        vpc_config = get_lambda_vpc_config(lambda_client, function_name)
        
        if vpc_config:
            vpc_configs.append(vpc_config)
            vpc_config_map[function_name] = vpc_config
            print(f"    Found VPC config: VPC={vpc_config['vpcId']}, "
                  f"Subnets={len(vpc_config['subnetIds'])}, "
                  f"SecurityGroups={len(vpc_config['securityGroupIds'])}")
    
    # Write VPC configs to JSON file
    if vpc_configs:
        output_file = export_dir / "lambda_vpc_configs.json"
        with output_file.open("w", encoding="utf-8") as f:
            json.dump(
                {
                    "vpcConfigs": vpc_configs,
                    "totalCount": len(vpc_configs),
                },
                f,
                indent=2,
            )
        print(f"\nExported {len(vpc_configs)} VPC configuration(s) to: {output_file}")
    else:
        print("\nNo VPC configurations found in Lambda functions.")
    
    return vpc_config_map


def export_lex_lambda_vpc_configs(
    lex_client,
    lambda_client,
    export_dir: Path,
    vpc_config_map: Dict[str, Dict[str, Any]],
) -> None:
    """Export VPC configurations from Lambda functions used by Lex bots."""
    print("\nRetrieving Lex bots...")
    
    try:
        bots = get_all_lex_bots(lex_client)
    except Exception as e:
        print(f"Error retrieving Lex bots: {e}", file=sys.stderr)
        return
    
    if not bots:
        print("No Lex bots found.")
        return
    
    print(f"Found {len(bots)} Lex bot(s).")
    
    lex_lambda_vpc_configs: List[Dict[str, Any]] = []
    processed_functions: Set[str] = set()
    
    for bot_summary in bots:
        bot_id = bot_summary.get("botId")
        bot_name = bot_summary.get("botName", "unknown")
        
        if not bot_id:
            continue
        
        print(f"  Processing Lex bot: {bot_name} ({bot_id})")
        
        # Get Lambda ARNs referenced by this bot
        lambda_arns = get_lex_bot_lambda_references(lex_client, bot_id)
        
        if not lambda_arns:
            continue
        
        # Check each Lambda function for VPC config
        for lambda_arn in lambda_arns:
            function_name = extract_lambda_name_from_arn(lambda_arn)
            if not function_name:
                continue
            
            # Check if we already have this function's VPC config
            if function_name in vpc_config_map:
                vpc_config = vpc_config_map[function_name].copy()
                vpc_config["usedByLexBot"] = {
                    "botId": bot_id,
                    "botName": bot_name,
                    "lambdaArn": lambda_arn,
                }
                lex_lambda_vpc_configs.append(vpc_config)
                processed_functions.add(function_name)
            else:
                # Function not in our direct list, check if it has VPC config
                print(f"    Checking Lambda function referenced by bot: {function_name}")
                vpc_config = get_lambda_vpc_config(lambda_client, function_name)
                if vpc_config:
                    vpc_config["usedByLexBot"] = {
                        "botId": bot_id,
                        "botName": bot_name,
                        "lambdaArn": lambda_arn,
                    }
                    lex_lambda_vpc_configs.append(vpc_config)
                    processed_functions.add(function_name)
    
    # Write Lex Lambda VPC configs to JSON file
    if lex_lambda_vpc_configs:
        output_file = export_dir / "lex_lambda_vpc_configs.json"
        with output_file.open("w", encoding="utf-8") as f:
            json.dump(
                {
                    "vpcConfigs": lex_lambda_vpc_configs,
                    "totalCount": len(lex_lambda_vpc_configs),
                },
                f,
                indent=2,
            )
        print(f"\nExported {len(lex_lambda_vpc_configs)} Lex Lambda VPC configuration(s) to: {output_file}")
    else:
        print("\nNo VPC configurations found in Lambda functions used by Lex bots.")


def export_all_vpc_ids(
    export_dir: Path,
    vpc_config_map: Dict[str, Dict[str, Any]],
) -> None:
    """Export a summary of all unique VPC IDs used."""
    vpc_ids: Set[str] = set()
    
    # Collect VPC IDs from all Lambda functions
    for vpc_config in vpc_config_map.values():
        vpc_id = vpc_config.get("vpcId")
        if vpc_id:
            vpc_ids.add(vpc_id)
    
    # Also check Lex Lambda VPC configs file if it exists
    lex_file = export_dir / "lex_lambda_vpc_configs.json"
    if lex_file.exists():
        try:
            with lex_file.open("r", encoding="utf-8") as f:
                lex_data = json.load(f)
                for vpc_config in lex_data.get("vpcConfigs", []):
                    vpc_id = vpc_config.get("vpcId")
                    if vpc_id:
                        vpc_ids.add(vpc_id)
        except Exception as e:
            print(f"  Failed to read Lex Lambda VPC configs: {e}", file=sys.stderr)
    
    # Write all VPC IDs to JSON file
    if vpc_ids:
        output_file = export_dir / "all_vpc_ids.json"
        with output_file.open("w", encoding="utf-8") as f:
            json.dump(
                {
                    "vpcIds": sorted(list(vpc_ids)),
                    "totalCount": len(vpc_ids),
                },
                f,
                indent=2,
            )
        print(f"\nExported {len(vpc_ids)} unique VPC ID(s) to: {output_file}")
        print(f"  VPC IDs: {', '.join(sorted(vpc_ids))}")
    else:
        print("\nNo VPC IDs found.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export VPC configurations from AWS resources."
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
    
    args = parser.parse_args()
    profile: str = args.profile
    region: str = args.region
    
    print(f"Using AWS profile '{profile}' in region '{region}'.")
    
    # Create session and clients
    session = boto3.Session(profile_name=profile, region_name=region)
    lambda_client = session.client("lambda", region_name=region)
    lex_client = session.client("lexv2-models", region_name=region)
    
    # Set up export directory
    script_dir = Path(__file__).resolve().parent
    export_dir = script_dir / "resources" / "vpc_configs"
    
    # Clean existing exports (optional - comment out if you want to keep existing)
    if export_dir.exists():
        shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Export directory: {export_dir}")
    
    # Export Lambda VPC configs (returns map for reuse)
    print("\n=== Exporting Lambda VPC Configurations ===")
    vpc_config_map = export_lambda_vpc_configs(lambda_client, export_dir)
    
    # Export Lex bot Lambda VPC configs
    print("\n=== Exporting Lex Bot Lambda VPC Configurations ===")
    export_lex_lambda_vpc_configs(lex_client, lambda_client, export_dir, vpc_config_map)
    
    # Export summary of all VPC IDs
    print("\n=== Exporting All VPC IDs Summary ===")
    export_all_vpc_ids(export_dir, vpc_config_map)
    
    print()
    print(f"VPC configuration export complete. Files are located in: {export_dir}")


if __name__ == "__main__":
    main()
