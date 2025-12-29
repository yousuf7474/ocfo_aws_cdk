#!/usr/bin/env python3
"""
Script to remove all CDK-deployed modules and flows from AWS Connect instances.

This script identifies and removes resources deployed by CDK based on naming patterns.
CDK-deployed resources typically have project prefixes (e.g., OCIO-, OFOS-, OFT-, OCFO-, OTR-).

Usage:
    python remove_cdk_resources.py [--dry-run]
"""

import boto3
import sys
import argparse
from typing import List, Dict, Set
from botocore.exceptions import ClientError

# AWS Configuration
AWS_PROFILE = "scai_stage"
AWS_REGION = "us-east-1"
AWS_ACCOUNT = "451949150028"

# Connect Instance Mappings
CONNECT_INSTANCES = {
    "otr-aws-test-c8d7f0be": {
        "instance_id": "fed579a9-e4c7-406f-bcc6-30e16433e001",
        "arn": "arn:aws:connect:us-east-1:451949150028:instance/fed579a9-e4c7-406f-bcc6-30e16433e001"
    },
    "oft-aws-test-c8358d1a": {
        "instance_id": "2ff334de-3e41-4577-9064-689666d2e2bc",
        "arn": "arn:aws:connect:us-east-1:451949150028:instance/2ff334de-3e41-4577-9064-689666d2e2bc"
    },
    "ofos-aws-test-c81d3df5": {
        "instance_id": "b91a1ef8-cf87-4184-b5ca-2eccc581a2da",
        "arn": "arn:aws:connect:us-east-1:451949150028:instance/b91a1ef8-cf87-4184-b5ca-2eccc581a2da"
    },
    "ocio-aws-test-c87af9d6": {
        "instance_id": "36ca5f84-4736-420b-841d-b8fd6567ee42",
        "arn": "arn:aws:connect:us-east-1:451949150028:instance/36ca5f84-4736-420b-841d-b8fd6567ee42"
    }
}

# Project prefixes used by CDK deployments (embedded in names)
CDK_PROJECT_PREFIXES = [
    "OCIO-",
    "OFOS-",
    "OFT-",
    "OCFO-",
    "OTR-",
    "dc-ocfo-",  # Alternative naming pattern
]

# Instance prefixes used by CDK deployments (prefixes the full name)
CDK_INSTANCE_PREFIXES = [
    "ocio-aws-",
    "oft-aws-",
    "ofos-aws-",
    "otr-aws-",
]

# Default AWS Connect flows/modules to preserve (common default names)
DEFAULT_RESOURCES = {
    "Sample inbound flow",
    "Sample customer queue flow",
    "Sample queue flow",
    "Sample queue",
    "Default customer queue",
    "Default queue",
    "Default agent hold",
    "Default agent transfer",
    "Default agent whisper",
    "Default customer hold",
    "Default customer whisper",
    "Default outbound",
    "Default queue transfer",
}


def is_cdk_deployed(name: str) -> bool:
    """
    Check if a resource name indicates it was deployed by CDK.
    
    CDK-deployed resources typically have:
    1. Instance prefixes (e.g., "ocio-aws-", "oft-aws-", "ofos-aws-", "otr-aws-")
    2. Project prefixes at the start (e.g., "OCIO-", "OFOS-", "OFT-", "OCFO-", "OTR-")
    
    We exclude default AWS Connect resources which are preserved.
    """
    if not name:
        return False
    
    # Skip default resources
    if is_default_resource(name):
        return False
    
    # Check if it starts with any instance prefix (most common CDK pattern)
    # Examples: "ocio-aws-BroadcastModule", "oft-aws-OFT-CCU-SMS-Module"
    for prefix in CDK_INSTANCE_PREFIXES:
        if name.startswith(prefix):
            return True
    
    # Check if it starts with any CDK project prefix directly
    # Examples: "OCFO-Agent-Whisper-Flow", "OCIO-SD-SMS-Module"
    for prefix in CDK_PROJECT_PREFIXES:
        if name.startswith(prefix):
            return True
    
    return False


def is_default_resource(name: str) -> bool:
    """Check if a resource is a default AWS Connect resource."""
    return name in DEFAULT_RESOURCES


def get_all_flows(connect_client, instance_id: str) -> List[Dict]:
    """Get all contact flows for an instance."""
    flows = []
    try:
        paginator = connect_client.get_paginator('list_contact_flows')
        for page in paginator.paginate(InstanceId=instance_id):
            flows.extend(page.get('ContactFlowSummaryList', []))
    except ClientError as e:
        print(f"  Error listing flows: {e}")
    return flows


def get_all_modules(connect_client, instance_id: str) -> List[Dict]:
    """Get all contact flow modules for an instance."""
    modules = []
    try:
        paginator = connect_client.get_paginator('list_contact_flow_modules')
        for page in paginator.paginate(InstanceId=instance_id):
            modules.extend(page.get('ContactFlowModulesSummaryList', []))
    except ClientError as e:
        print(f"  Error listing modules: {e}")
    return modules


def delete_flow(connect_client, instance_id: str, flow_id: str, flow_name: str, dry_run: bool = False) -> bool:
    """Delete a contact flow."""
    if dry_run:
        print(f"    [DRY RUN] Would delete flow: {flow_name} (ID: {flow_id})")
        return True
    
    try:
        connect_client.delete_contact_flow(
            InstanceId=instance_id,
            ContactFlowId=flow_id
        )
        print(f"    ✓ Deleted flow: {flow_name} (ID: {flow_id})")
        return True
    except ClientError as e:
        print(f"    ✗ Error deleting flow {flow_name} (ID: {flow_id}): {e}")
        return False


def delete_module(connect_client, instance_id: str, module_id: str, module_name: str, dry_run: bool = False) -> bool:
    """Delete a contact flow module."""
    if dry_run:
        print(f"    [DRY RUN] Would delete module: {module_name} (ID: {module_id})")
        return True
    
    try:
        connect_client.delete_contact_flow_module(
            InstanceId=instance_id,
            ContactFlowModuleId=module_id
        )
        print(f"    ✓ Deleted module: {module_name} (ID: {module_id})")
        return True
    except ClientError as e:
        print(f"    ✗ Error deleting module {module_name} (ID: {module_id}): {e}")
        return False


def process_instance(
    connect_client,
    instance_name: str,
    instance_id: str,
    dry_run: bool = False
) -> Dict[str, int]:
    """Process a single Connect instance and remove CDK-deployed resources."""
    print(f"\n{'='*80}")
    print(f"Processing instance: {instance_name}")
    print(f"Instance ID: {instance_id}")
    print(f"{'='*80}")
    
    stats = {
        "flows_found": 0,
        "flows_deleted": 0,
        "modules_found": 0,
        "modules_deleted": 0,
        "flows_skipped": 0,
        "modules_skipped": 0,
    }
    
    # Process flows
    print(f"\n📋 Listing contact flows...")
    flows = get_all_flows(connect_client, instance_id)
    print(f"  Found {len(flows)} total flows")
    
    cdk_flows = []
    for flow in flows:
        flow_name = flow.get('Name', '')
        flow_id = flow.get('Id', '')
        flow_state = flow.get('ContactFlowState', '')
        
        stats["flows_found"] += 1
        
        # Skip default resources
        if is_default_resource(flow_name):
            print(f"  ⊘ Skipping default flow: {flow_name}")
            stats["flows_skipped"] += 1
            continue
        
        # Check if CDK-deployed
        if is_cdk_deployed(flow_name):
            cdk_flows.append((flow_id, flow_name, flow_state))
        else:
            print(f"  ⊘ Skipping non-CDK flow: {flow_name}")
            stats["flows_skipped"] += 1
    
    print(f"\n  Found {len(cdk_flows)} CDK-deployed flows to remove")
    for flow_id, flow_name, flow_state in cdk_flows:
        if flow_state == 'ACTIVE':
            print(f"  ⚠ Warning: Flow '{flow_name}' is ACTIVE. Deleting anyway...")
        delete_flow(connect_client, instance_id, flow_id, flow_name, dry_run)
        stats["flows_deleted"] += 1
    
    # Process modules
    print(f"\n📋 Listing contact flow modules...")
    modules = get_all_modules(connect_client, instance_id)
    print(f"  Found {len(modules)} total modules")
    
    cdk_modules = []
    for module in modules:
        module_name = module.get('Name', '')
        module_id = module.get('Id', '')
        module_state = module.get('ContactFlowModuleState', '')
        
        stats["modules_found"] += 1
        
        # Skip default resources
        if is_default_resource(module_name):
            print(f"  ⊘ Skipping default module: {module_name}")
            stats["modules_skipped"] += 1
            continue
        
        # Check if CDK-deployed
        if is_cdk_deployed(module_name):
            cdk_modules.append((module_id, module_name, module_state))
        else:
            print(f"  ⊘ Skipping non-CDK module: {module_name}")
            stats["modules_skipped"] += 1
    
    print(f"\n  Found {len(cdk_modules)} CDK-deployed modules to remove")
    for module_id, module_name, module_state in cdk_modules:
        if module_state == 'ACTIVE':
            print(f"  ⚠ Warning: Module '{module_name}' is ACTIVE. Deleting anyway...")
        delete_module(connect_client, instance_id, module_id, module_name, dry_run)
        stats["modules_deleted"] += 1
    
    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Remove CDK-deployed modules and flows from AWS Connect instances"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run without actually deleting resources"
    )
    args = parser.parse_args()
    
    # Create boto3 session with profile
    try:
        session = boto3.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
        connect_client = session.client('connect', region_name=AWS_REGION)
    except Exception as e:
        print(f"Error creating AWS session: {e}")
        print(f"Make sure AWS profile '{AWS_PROFILE}' is configured.")
        sys.exit(1)
    
    print("="*80)
    print("AWS Connect CDK Resource Cleanup Script")
    print("="*80)
    print(f"AWS Profile: {AWS_PROFILE}")
    print(f"Region: {AWS_REGION}")
    print(f"Account: {AWS_ACCOUNT}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE DELETE'}")
    print("="*80)
    
    if not args.dry_run:
        response = input("\n⚠️  WARNING: This will DELETE resources. Type 'yes' to continue: ")
        if response.lower() != 'yes':
            print("Aborted.")
            sys.exit(0)
    
    total_stats = {
        "flows_found": 0,
        "flows_deleted": 0,
        "modules_found": 0,
        "modules_deleted": 0,
        "flows_skipped": 0,
        "modules_skipped": 0,
    }
    
    # Process each instance
    for instance_name, instance_info in CONNECT_INSTANCES.items():
        instance_id = instance_info["instance_id"]
        stats = process_instance(connect_client, instance_name, instance_id, args.dry_run)
        
        # Accumulate stats
        for key in total_stats:
            total_stats[key] += stats[key]
    
    # Print summary
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    print(f"Total flows found: {total_stats['flows_found']}")
    print(f"  - CDK flows deleted: {total_stats['flows_deleted']}")
    print(f"  - Flows skipped: {total_stats['flows_skipped']}")
    print(f"Total modules found: {total_stats['modules_found']}")
    print(f"  - CDK modules deleted: {total_stats['modules_deleted']}")
    print(f"  - Modules skipped: {total_stats['modules_skipped']}")
    print("="*80)
    
    if args.dry_run:
        print("\n⚠️  This was a DRY RUN. No resources were actually deleted.")
        print("Run without --dry-run to perform actual deletions.")


if __name__ == "__main__":
    main()

