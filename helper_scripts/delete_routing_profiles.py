#!/usr/bin/env python3
"""
Script to delete routing profiles from AWS Connect instances.

Usage:
    python delete_routing_profiles.py [--dry-run] [--all]
"""

import boto3
import sys
import argparse
from typing import List, Dict
from botocore.exceptions import ClientError

# AWS Configuration
AWS_PROFILE = "scai_stage"
AWS_REGION = "us-east-1"

# Connect Instance Mappings
CONNECT_INSTANCES = {
    "otr-aws-test-c8d7f0be": {
        "instance_id": "fed579a9-e4c7-406f-bcc6-30e16433e001",
    },
    "oft-aws-test-c8358d1a": {
        "instance_id": "2ff334de-3e41-4577-9064-689666d2e2bc",
    },
    "ofos-aws-test-c81d3df5": {
        "instance_id": "b91a1ef8-cf87-4184-b5ca-2eccc581a2da",
    },
    "ocio-aws-test-c87af9d6": {
        "instance_id": "36ca5f84-4736-420b-841d-b8fd6567ee42",
    }
}

# Default routing profiles to preserve
DEFAULT_PROFILES = {
    "Basic Routing Profile",
}

# Routing profiles to delete (even if they seem like defaults)
PROFILES_TO_DELETE = {
    "DefaultRoutingProfile",
    "Default Routing Profile",
}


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
        error_msg = e.response.get('Error', {}).get('Message', '')
        if error_code == 'ResourceInUseException':
            print(f"    ⊘ Skipping routing profile {profile_name} (ID: {profile_id}): Resource in use - {error_msg}")
        else:
            print(f"    ✗ Error deleting routing profile {profile_name} (ID: {profile_id}): {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Delete routing profiles from AWS Connect instances"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run without actually deleting resources"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Delete ALL routing profiles (not just CDK-deployed ones)"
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
    print("AWS Connect Routing Profile Deletion Script")
    print("="*80)
    print(f"AWS Profile: {AWS_PROFILE}")
    print(f"Region: {AWS_REGION}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE DELETE'}")
    print("="*80)
    
    if not args.dry_run:
        response = input("\n⚠️  WARNING: This will DELETE routing profiles. Type 'yes' to continue: ")
        if response.lower() != 'yes':
            print("Aborted.")
            sys.exit(0)
    
    total_deleted = 0
    total_skipped = 0
    
    # Process each instance
    for instance_name, instance_info in CONNECT_INSTANCES.items():
        instance_id = instance_info["instance_id"]
        
        print(f"\n{'='*80}")
        print(f"Processing instance: {instance_name}")
        print(f"Instance ID: {instance_id}")
        print(f"{'='*80}")
        
        profiles = get_all_routing_profiles(connect_client, instance_id)
        print(f"\nFound {len(profiles)} total routing profiles")
        
        for profile in profiles:
            profile_name = profile.get('Name', '')
            profile_id = profile.get('Id', '')
            
            # Always skip Basic Routing Profile
            if profile_name in DEFAULT_PROFILES:
                print(f"  ⊘ Skipping default routing profile: {profile_name}")
                total_skipped += 1
                continue
            
            # Always delete DefaultRoutingProfile/Default Routing Profile
            if profile_name in PROFILES_TO_DELETE:
                if delete_routing_profile(connect_client, instance_id, profile_id, profile_name, args.dry_run):
                    total_deleted += 1
                else:
                    total_skipped += 1
                continue
            
            # For other profiles, only delete if --all is specified
            if args.all:
                if delete_routing_profile(connect_client, instance_id, profile_id, profile_name, args.dry_run):
                    total_deleted += 1
                else:
                    total_skipped += 1
            else:
                print(f"  ⊘ Skipping routing profile: {profile_name} (use --all to delete)")
                total_skipped += 1
    
    # Print summary
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    print(f"Routing profiles deleted: {total_deleted}")
    print(f"Routing profiles skipped: {total_skipped}")
    print("="*80)
    
    if args.dry_run:
        print("\n⚠️  This was a DRY RUN. No resources were actually deleted.")
        print("Run without --dry-run to perform actual deletions.")


if __name__ == "__main__":
    main()

