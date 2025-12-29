#!/usr/bin/env python3
"""
Script to remove hours of operations, queues, and prompts from AWS Connect instances.

This script removes resources in the proper order to handle dependencies:
1. Prompts (independent)
2. Queues (may reference hours of operations)
3. Hours of Operations (may be referenced by queues)

Usage:
    python remove_connect_resources.py [--dry-run]
"""

import boto3
import sys
import argparse
import time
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
    "ocfo-",  # Lowercase variant
    "OTR-",
    "dc-ocfo-",  # Alternative naming pattern
]

# Instance prefixes used by CDK deployments (prefixes the full name)
CDK_INSTANCE_PREFIXES = [
    "ocio-aws-",
    "oft-aws-",
    "ofos-aws-",
    "ocfo-aws-",  # OCFO instance prefix
    "otr-aws-",
]

# Default AWS Connect resources to preserve (case-insensitive matching)
DEFAULT_RESOURCES = {
    "Sample inbound flow",
    "Sample customer queue flow",
    "Sample queue flow",
    "Sample queue",
    "Default customer queue",
    "Default queue",
    "BasicQueue",  # Basic queue that always exists
    "Basic Hours",  # Basic hours that always exists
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
    
    # ALWAYS skip default resources first - never delete them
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
    """
    Check if a resource is a default AWS Connect resource.
    Uses case-insensitive matching to catch variations.
    """
    if not name:
        return False
    
    name_lower = name.lower().strip()
    
    # Check exact match (case-insensitive)
    for default in DEFAULT_RESOURCES:
        if name_lower == default.lower():
            return True
    
    # Check if name starts with "default" or "sample" or "basic" (case-insensitive)
    # These are common AWS Connect default resource prefixes
    if name_lower.startswith(("default ", "sample ", "basic ")):
        return True
    
    return False


def get_all_prompts(connect_client, instance_id: str) -> List[Dict]:
    """Get all prompts for an instance."""
    prompts = []
    try:
        paginator = connect_client.get_paginator('list_prompts')
        for page in paginator.paginate(InstanceId=instance_id):
            prompts.extend(page.get('PromptSummaryList', []))
    except ClientError as e:
        print(f"  Error listing prompts: {e}")
    return prompts


def get_all_queues(connect_client, instance_id: str) -> List[Dict]:
    """Get all queues for an instance."""
    queues = []
    try:
        paginator = connect_client.get_paginator('list_queues')
        for page in paginator.paginate(InstanceId=instance_id):
            queues.extend(page.get('QueueSummaryList', []))
    except ClientError as e:
        print(f"  Error listing queues: {e}")
    return queues


def get_all_hours_of_operations(connect_client, instance_id: str) -> List[Dict]:
    """Get all hours of operations for an instance."""
    hours_list = []
    try:
        paginator = connect_client.get_paginator('list_hours_of_operations')
        for page in paginator.paginate(InstanceId=instance_id):
            hours_list.extend(page.get('HoursOfOperationSummaryList', []))
    except ClientError as e:
        print(f"  Error listing hours of operations: {e}")
    return hours_list


def get_all_routing_profiles(connect_client, instance_id: str) -> List[Dict]:
    """Get all routing profiles for an instance."""
    profiles = []
    try:
        paginator = connect_client.get_paginator('list_routing_profiles')
        for page in paginator.paginate(InstanceId=instance_id):
            profiles.extend(page.get('RoutingProfileSummaryList', []))
    except ClientError as e:
        print(f"  Error listing routing profiles: {e}")
    return profiles


def delete_routing_profile(connect_client, instance_id: str, profile_id: str, profile_name: str, dry_run: bool = False) -> bool:
    """Delete a routing profile."""
    if dry_run:
        print(f"    [DRY RUN] Would delete routing profile: {profile_name} (ID: {profile_id})")
        return True
    
    try:
        connect_client.delete_routing_profile(
            InstanceId=instance_id,
            RoutingProfileId=profile_id
        )
        print(f"    ✓ Deleted routing profile: {profile_name} (ID: {profile_id})")
        return True
    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == 'ResourceInUseException':
            print(f"    ⊘ Skipping routing profile {profile_name} (ID: {profile_id}): Resource in use")
        else:
            print(f"    ✗ Error deleting routing profile {profile_name} (ID: {profile_id}): {e}")
        return False


def remove_queue_from_routing_profiles(connect_client, instance_id: str, queue_id: str, queue_name: str, dry_run: bool = False) -> bool:
    """Remove a queue from all routing profiles that reference it."""
    if dry_run:
        return True
    
    try:
        routing_profiles = get_all_routing_profiles(connect_client, instance_id)
        removed_from = []
        
        for profile in routing_profiles:
            profile_id = profile.get('Id', '')
            profile_name = profile.get('Name', '')
            
            try:
                # Get routing profile details
                profile_details = connect_client.describe_routing_profile(
                    InstanceId=instance_id,
                    RoutingProfileId=profile_id
                )
                
                queue_configs = profile_details.get('RoutingProfile', {}).get('QueueConfigs', [])
                default_outbound_queue_id = profile_details.get('RoutingProfile', {}).get('DefaultOutboundQueueId', '')
                
                # Check if queue is referenced
                queue_referenced = False
                new_queue_configs = []
                
                for queue_config in queue_configs:
                    # Queue config structure: QueueReference.QueueId or QueueId
                    config_queue_id = queue_config.get('QueueReference', {}).get('QueueId') or queue_config.get('QueueId')
                    if config_queue_id == queue_id:
                        queue_referenced = True
                    else:
                        new_queue_configs.append(queue_config)
                
                # If queue is default outbound queue, we need to set a different one or remove it
                if default_outbound_queue_id == queue_id:
                    queue_referenced = True
                    # Set to BasicQueue if available, or first available queue
                    basic_queue_id = None
                    for q in get_all_queues(connect_client, instance_id):
                        if q.get('Name') == 'BasicQueue':
                            basic_queue_id = q.get('Id')
                            break
                    
                    if not basic_queue_id and new_queue_configs:
                        basic_queue_id = new_queue_configs[0].get('QueueId')
                    
                    if basic_queue_id:
                        default_outbound_queue_id = basic_queue_id
                    else:
                        default_outbound_queue_id = None
                
                # Update routing profile if queue was referenced
                if queue_referenced:
                    try:
                        # Try to disassociate the queue from routing profile for all channels
                        channels = ['VOICE', 'CHAT', 'TASK']
                        for channel in channels:
                            try:
                                connect_client.disassociate_routing_profile_queues(
                                    InstanceId=instance_id,
                                    RoutingProfileId=profile_id,
                                    QueueReferences=[{
                                        'QueueId': queue_id,
                                        'Channel': channel
                                    }]
                                )
                            except ClientError:
                                # Channel might not exist, continue
                                pass
                        
                        # Also update default outbound queue if needed
                        if default_outbound_queue_id and default_outbound_queue_id != queue_id:
                            try:
                                connect_client.update_routing_profile_default_outbound_queue(
                                    InstanceId=instance_id,
                                    RoutingProfileId=profile_id,
                                    DefaultOutboundQueueId=default_outbound_queue_id
                                )
                            except ClientError:
                                pass
                        
                        removed_from.append(profile_name)
                        print(f"      Disassociated queue {queue_name} from routing profile: {profile_name}")
                    except ClientError as e:
                        # If disassociate doesn't work, try associate with remaining queues
                        try:
                            if new_queue_configs:
                                queue_refs = []
                                for qc in new_queue_configs:
                                    qref = qc.get('QueueReference', {})
                                    if qref:
                                        queue_refs.append({
                                            'QueueId': qref.get('QueueId'),
                                            'Channel': qref.get('Channel', 'VOICE')
                                        })
                                
                                if queue_refs:
                                    connect_client.associate_routing_profile_queues(
                                        InstanceId=instance_id,
                                        RoutingProfileId=profile_id,
                                        QueueConfigs=[{
                                            'QueueReference': qr,
                                            'Priority': qc.get('Priority', 1),
                                            'Delay': qc.get('Delay', 0)
                                        } for qr, qc in zip(queue_refs, new_queue_configs)]
                                    )
                                    removed_from.append(profile_name)
                                    print(f"      Updated routing profile {profile_name} to remove queue {queue_name}")
                        except ClientError:
                            # If all else fails, just note it
                            print(f"      Could not remove queue {queue_name} from routing profile {profile_name}: {e}")
            
            except ClientError as e:
                # Skip if we can't update this profile
                continue
        
        return len(removed_from) > 0
    
    except Exception as e:
        print(f"      Error removing queue from routing profiles: {e}")
        return False


def delete_prompt(connect_client, instance_id: str, prompt_id: str, prompt_name: str, dry_run: bool = False) -> bool:
    """Delete a prompt."""
    if dry_run:
        print(f"    [DRY RUN] Would delete prompt: {prompt_name} (ID: {prompt_id})")
        return True
    
    try:
        connect_client.delete_prompt(
            InstanceId=instance_id,
            PromptId=prompt_id
        )
        print(f"    ✓ Deleted prompt: {prompt_name} (ID: {prompt_id})")
        return True
    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == 'ResourceInUseException':
            print(f"    ⊘ Skipping prompt {prompt_name} (ID: {prompt_id}): Resource in use")
        else:
            print(f"    ✗ Error deleting prompt {prompt_name} (ID: {prompt_id}): {e}")
        return False


def delete_queue(connect_client, instance_id: str, queue_id: str, queue_name: str, dry_run: bool = False) -> bool:
    """Delete a queue with retry logic and reference removal for resources in use."""
    if dry_run:
        print(f"    [DRY RUN] Would delete queue: {queue_name} (ID: {queue_id})")
        return True
    
    max_retries = 20
    retry_delay = 5  # seconds
    
    for attempt in range(max_retries):
        try:
            connect_client.delete_queue(
                InstanceId=instance_id,
                QueueId=queue_id
            )
            print(f"    ✓ Deleted queue: {queue_name} (ID: {queue_id})")
            return True
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', '')
            if error_code == 'ResourceInUseException':
                # On first attempt, try to remove references
                if attempt == 0:
                    print(f"    ⚠ Queue {queue_name} in use, removing references...")
                    remove_queue_from_routing_profiles(connect_client, instance_id, queue_id, queue_name, dry_run)
                    print(f"    ⏳ Waiting 10s for changes to propagate...")
                    time.sleep(10)  # Wait longer for updates to propagate
                
                if attempt < max_retries - 1:
                    print(f"    ⏳ Queue {queue_name} in use, retrying in {retry_delay}s... (attempt {attempt + 1}/{max_retries})")
                    time.sleep(retry_delay)
                    retry_delay = min(retry_delay + 3, 20)  # Gradually increase delay, max 20s
                else:
                    print(f"    ✗ Failed to delete queue {queue_name} (ID: {queue_id}): Resource still in use after {max_retries} attempts")
                    print(f"    ⚠ Queue may be referenced in contact flows. Manual cleanup may be required.")
                    return False
            else:
                print(f"    ✗ Error deleting queue {queue_name} (ID: {queue_id}): {e}")
                return False
    
    return False


def remove_hours_from_queues(connect_client, instance_id: str, hours_id: str, hours_name: str, dry_run: bool = False) -> bool:
    """Remove hours of operation association from queues that reference it."""
    if dry_run:
        return True
    
    try:
        queues = get_all_queues(connect_client, instance_id)
        updated_queues = []
        
        # Find BasicQueue or Basic Hours to use as replacement
        basic_hours_id = None
        basic_queue_id = None
        for hours in get_all_hours_of_operations(connect_client, instance_id):
            if hours.get('Name') == 'Basic Hours':
                basic_hours_id = hours.get('Id')
                break
        
        for queue in queues:
            if queue.get('Name') == 'BasicQueue':
                basic_queue_id = queue.get('Id')
                break
        
        for queue in queues:
            queue_id = queue.get('Id', '')
            queue_name = queue.get('Name', '')
            
            try:
                # Get queue details
                queue_details = connect_client.describe_queue(
                    InstanceId=instance_id,
                    QueueId=queue_id
                )
                
                queue_hours_id = queue_details.get('Queue', {}).get('HoursOfOperationId', '')
                
                # If this queue uses the hours we want to delete, update it
                if queue_hours_id == hours_id:
                    replacement_hours_id = basic_hours_id if basic_hours_id else None
                    
                    if replacement_hours_id:
                        connect_client.update_queue(
                            InstanceId=instance_id,
                            QueueId=queue_id,
                            HoursOfOperationId=replacement_hours_id
                        )
                        updated_queues.append(queue_name)
                        print(f"      Updated queue {queue_name} to use Basic Hours instead of {hours_name}")
            
            except ClientError as e:
                # Skip if we can't update this queue
                continue
        
        return len(updated_queues) > 0
    
    except Exception as e:
        print(f"      Error removing hours from queues: {e}")
        return False


def delete_hours_of_operation(connect_client, instance_id: str, hours_id: str, hours_name: str, dry_run: bool = False) -> bool:
    """Delete hours of operation with retry logic and reference removal for resources in use."""
    if dry_run:
        print(f"    [DRY RUN] Would delete hours of operation: {hours_name} (ID: {hours_id})")
        return True
    
    max_retries = 20
    retry_delay = 5  # seconds
    
    for attempt in range(max_retries):
        try:
            connect_client.delete_hours_of_operation(
                InstanceId=instance_id,
                HoursOfOperationId=hours_id
            )
            print(f"    ✓ Deleted hours of operation: {hours_name} (ID: {hours_id})")
            return True
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', '')
            if error_code == 'ResourceInUseException':
                # On first attempt, try to remove references
                if attempt == 0:
                    print(f"    ⚠ Hours of operation {hours_name} in use, removing references...")
                    remove_hours_from_queues(connect_client, instance_id, hours_id, hours_name, dry_run)
                    print(f"    ⏳ Waiting 10s for changes to propagate...")
                    time.sleep(10)  # Wait longer for updates to propagate
                
                if attempt < max_retries - 1:
                    print(f"    ⏳ Hours of operation {hours_name} in use, retrying in {retry_delay}s... (attempt {attempt + 1}/{max_retries})")
                    time.sleep(retry_delay)
                    retry_delay = min(retry_delay + 3, 20)  # Gradually increase delay, max 20s
                else:
                    print(f"    ✗ Failed to delete hours of operation {hours_name} (ID: {hours_id}): Resource still in use after {max_retries} attempts")
                    return False
            else:
                print(f"    ✗ Error deleting hours of operation {hours_name} (ID: {hours_id}): {e}")
                return False
    
    return False


def process_instance(
    connect_client,
    instance_name: str,
    instance_id: str,
    dry_run: bool = False,
    delete_all: bool = False
) -> Dict[str, int]:
    """Process a single Connect instance and remove resources in proper order."""
    print(f"\n{'='*80}")
    print(f"Processing instance: {instance_name}")
    print(f"Instance ID: {instance_id}")
    print(f"{'='*80}")
    
    stats = {
        "prompts_found": 0,
        "prompts_deleted": 0,
        "prompts_skipped": 0,
        "queues_found": 0,
        "queues_deleted": 0,
        "queues_skipped": 0,
        "hours_found": 0,
        "hours_deleted": 0,
        "hours_skipped": 0,
    }
    
    # Step 1: Process Prompts (SKIPPED - prompts are not deleted)
    print(f"\n📋 Step 1: Listing prompts...")
    prompts = get_all_prompts(connect_client, instance_id)
    print(f"  Found {len(prompts)} total prompts")
    print(f"  ⊘ Skipping all prompts - prompts are not deleted by this script")
    
    # Count all prompts as skipped
    for prompt in prompts:
        prompt_name = prompt.get('Name', '')
        stats["prompts_found"] += 1
        stats["prompts_skipped"] += 1
    
    # Step 2: Process Queues (may reference hours of operations)
    print(f"\n📋 Step 2: Listing queues...")
    queues = get_all_queues(connect_client, instance_id)
    print(f"  Found {len(queues)} total queues")
    
    cdk_queues = []
    for queue in queues:
        queue_name = queue.get('Name', '')
        queue_id = queue.get('Id', '')
        queue_arn = queue.get('Arn', '')
        
        stats["queues_found"] += 1
        
        # Skip default resources
        if is_default_resource(queue_name):
            print(f"  ⊘ Skipping default queue: {queue_name}")
            stats["queues_skipped"] += 1
            continue
        
        # Check if CDK-deployed or if we're deleting all
        if delete_all or is_cdk_deployed(queue_name):
            cdk_queues.append((queue_id, queue_name, queue_arn))
        else:
            print(f"  ⊘ Skipping non-CDK queue: {queue_name}")
            stats["queues_skipped"] += 1
    
    print(f"\n  Found {len(cdk_queues)} queues to remove")
    for queue_id, queue_name, queue_arn in cdk_queues:
        if delete_queue(connect_client, instance_id, queue_id, queue_name, dry_run):
            stats["queues_deleted"] += 1
        else:
            stats["queues_skipped"] += 1
    
    # Small delay to allow AWS to process deletions and release hours references
    if not dry_run and cdk_queues:
        time.sleep(3)
    
    # Step 3: Process Hours of Operations (may be referenced by queues, delete last)
    print(f"\n📋 Step 3: Listing hours of operations...")
    hours_list = get_all_hours_of_operations(connect_client, instance_id)
    print(f"  Found {len(hours_list)} total hours of operations")
    
    cdk_hours = []
    for hours in hours_list:
        hours_name = hours.get('Name', '')
        hours_id = hours.get('Id', '')
        hours_arn = hours.get('Arn', '')
        
        stats["hours_found"] += 1
        
        # Skip default resources (if any)
        if is_default_resource(hours_name):
            print(f"  ⊘ Skipping default hours of operation: {hours_name}")
            stats["hours_skipped"] += 1
            continue
        
        # Check if CDK-deployed or if we're deleting all
        if delete_all or is_cdk_deployed(hours_name):
            cdk_hours.append((hours_id, hours_name, hours_arn))
        else:
            print(f"  ⊘ Skipping non-CDK hours of operation: {hours_name}")
            stats["hours_skipped"] += 1
    
    print(f"\n  Found {len(cdk_hours)} hours of operations to remove")
    for hours_id, hours_name, hours_arn in cdk_hours:
        if delete_hours_of_operation(connect_client, instance_id, hours_id, hours_name, dry_run):
            stats["hours_deleted"] += 1
        else:
            stats["hours_skipped"] += 1
    
    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Remove hours of operations, queues, and prompts from AWS Connect instances"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run without actually deleting resources"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Delete ALL non-default resources (not just CDK-deployed ones)"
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
    print("AWS Connect Resource Cleanup Script")
    print("="*80)
    print(f"AWS Profile: {AWS_PROFILE}")
    print(f"Region: {AWS_REGION}")
    print(f"Account: {AWS_ACCOUNT}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE DELETE'}")
    print("="*80)
    print("\nDeletion order:")
    print("  1. Prompts (SKIPPED - not deleted)")
    print("  2. Queues (may reference hours of operations)")
    print("  3. Hours of Operations (may be referenced by queues)")
    print(f"\nMode: {'Delete ALL non-default resources' if args.all else 'Delete only CDK-deployed resources'}")
    print("="*80)
    
    if not args.dry_run:
        response = input("\n⚠️  WARNING: This will DELETE resources. Type 'yes' to continue: ")
        if response.lower() != 'yes':
            print("Aborted.")
            sys.exit(0)
    
    total_stats = {
        "prompts_found": 0,
        "prompts_deleted": 0,
        "prompts_skipped": 0,
        "queues_found": 0,
        "queues_deleted": 0,
        "queues_skipped": 0,
        "hours_found": 0,
        "hours_deleted": 0,
        "hours_skipped": 0,
    }
    
    # Process each instance
    for instance_name, instance_info in CONNECT_INSTANCES.items():
        instance_id = instance_info["instance_id"]
        stats = process_instance(connect_client, instance_name, instance_id, args.dry_run, args.all)
        
        # Accumulate stats
        for key in total_stats:
            total_stats[key] += stats[key]
    
    # Print summary
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    print(f"Total prompts found: {total_stats['prompts_found']}")
    print(f"  - Prompts deleted: {total_stats['prompts_deleted']}")
    print(f"  - Prompts skipped: {total_stats['prompts_skipped']}")
    print(f"\nTotal queues found: {total_stats['queues_found']}")
    print(f"  - Queues deleted: {total_stats['queues_deleted']}")
    print(f"  - Queues skipped: {total_stats['queues_skipped']}")
    print(f"\nTotal hours of operations found: {total_stats['hours_found']}")
    print(f"  - Hours deleted: {total_stats['hours_deleted']}")
    print(f"  - Hours skipped: {total_stats['hours_skipped']}")
    print("="*80)
    
    if args.dry_run:
        print("\n⚠️  This was a DRY RUN. No resources were actually deleted.")
        print("Run without --dry-run to perform actual deletions.")


if __name__ == "__main__":
    main()

