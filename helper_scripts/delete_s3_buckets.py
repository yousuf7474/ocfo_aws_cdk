#!/usr/bin/env python3
"""
Script to delete multiple S3 buckets and all their contents.
"""

import boto3
from botocore.exceptions import ClientError
import sys
import fnmatch

# Bucket names/patterns to delete (use * for wildcard matching)
BUCKET_PATTERNS = [
    "cdk-hnb659fds-assets-451949150028-us-east-1",
    "codepipeline-us-east-1-401048291335",
    "ocio-aws-dev-connect-artifacts-451949150028-us-east-1",
    "ocio-aws-dev-connect-reso-pipelineartifactsbucketa-*",
    "ofos-aws-dev-connect-artifacts-451949150028-us-east-1",
    "ofos-aws-dev-connect-reso-pipelineartifactsbucketa-*",
    "oft-aws-dev-connect-artifacts-451949150028-us-east-1",
    "oft-aws-dev-connect-resou-pipelineartifactsbucketa-*",
    "otr-aws-dev-connect-artifacts-451949150028-us-east-1",
    "otr-aws-dev-connect-resou-pipelineartifactsbucketa-*"
]

AWS_PROFILE = "scai_stage"
AWS_REGION = "us-east-1"


def list_all_buckets(s3_client):
    """List all buckets in the account."""
    try:
        response = s3_client.list_buckets()
        return [bucket['Name'] for bucket in response.get('Buckets', [])]
    except ClientError as e:
        print(f"Error listing buckets: {e}")
        return []


def match_buckets(bucket_list, patterns):
    """Match bucket names against wildcard patterns."""
    matched_buckets = set()
    
    for pattern in patterns:
        if '*' in pattern:
            # Wildcard pattern - match against all buckets
            for bucket in bucket_list:
                if fnmatch.fnmatch(bucket, pattern):
                    matched_buckets.add(bucket)
        else:
            # Exact match
            if pattern in bucket_list:
                matched_buckets.add(pattern)
    
    return sorted(list(matched_buckets))


def resolve_bucket_patterns(s3_client, patterns):
    """Resolve wildcard patterns to actual bucket names."""
    print("Resolving bucket patterns...")
    all_buckets = list_all_buckets(s3_client)
    
    if not all_buckets:
        print("  No buckets found in account.")
        return []
    
    print(f"  Found {len(all_buckets)} total buckets in account")
    
    matched_buckets = match_buckets(all_buckets, patterns)
    
    if matched_buckets:
        print(f"  Matched {len(matched_buckets)} buckets:")
        for bucket in matched_buckets:
            print(f"    - {bucket}")
    else:
        print("  No buckets matched the patterns.")
    
    return matched_buckets


def delete_bucket_contents(s3_client, bucket_name):
    """Delete all objects and versions from a bucket."""
    try:
        # Check if bucket exists
        s3_client.head_bucket(Bucket=bucket_name)
    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == '404':
            print(f"  Bucket '{bucket_name}' does not exist. Skipping...")
            return True
        else:
            print(f"  Error checking bucket '{bucket_name}': {e}")
            return False

    print(f"  Emptying bucket '{bucket_name}'...")
    
    # Delete all object versions (for versioned buckets)
    try:
        paginator = s3_client.get_paginator('list_object_versions')
        pages = paginator.paginate(Bucket=bucket_name)
        
        delete_keys = []
        for page in pages:
            # Delete object versions
            if 'Versions' in page:
                for version in page['Versions']:
                    delete_keys.append({
                        'Key': version['Key'],
                        'VersionId': version['VersionId']
                    })
            
            # Delete delete markers
            if 'DeleteMarkers' in page:
                for marker in page['DeleteMarkers']:
                    delete_keys.append({
                        'Key': marker['Key'],
                        'VersionId': marker['VersionId']
                    })
            
            # Delete in batches of 1000 (S3 limit)
            while delete_keys:
                batch = delete_keys[:1000]
                s3_client.delete_objects(
                    Bucket=bucket_name,
                    Delete={'Objects': batch}
                )
                delete_keys = delete_keys[1000:]
                print(f"    Deleted {len(batch)} object versions/markers...")
    except ClientError as e:
        if e.response.get('Error', {}).get('Code') != 'NoSuchBucket':
            print(f"    Warning: Error listing versions: {e}")
    
    # Delete all objects (for non-versioned buckets or remaining objects)
    try:
        paginator = s3_client.get_paginator('list_objects_v2')
        pages = paginator.paginate(Bucket=bucket_name)
        
        delete_keys = []
        for page in pages:
            if 'Contents' in page:
                for obj in page['Contents']:
                    delete_keys.append({'Key': obj['Key']})
            
            # Delete in batches of 1000
            while delete_keys:
                batch = delete_keys[:1000]
                s3_client.delete_objects(
                    Bucket=bucket_name,
                    Delete={'Objects': batch}
                )
                delete_keys = delete_keys[1000:]
                print(f"    Deleted {len(batch)} objects...")
    except ClientError as e:
        if e.response.get('Error', {}).get('Code') != 'NoSuchBucket':
            print(f"    Warning: Error listing objects: {e}")
    
    return True


def delete_bucket(s3_client, bucket_name):
    """Delete an empty S3 bucket."""
    try:
        s3_client.delete_bucket(Bucket=bucket_name)
        print(f"  ✓ Successfully deleted bucket '{bucket_name}'")
        return True
    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == 'NoSuchBucket':
            print(f"  Bucket '{bucket_name}' does not exist. Skipping...")
            return True
        else:
            print(f"  ✗ Error deleting bucket '{bucket_name}': {e}")
            return False


def main():
    """Main function to delete all specified buckets."""
    print(f"Using AWS Profile: {AWS_PROFILE}")
    print(f"Region: {AWS_REGION}")
    print(f"Bucket patterns: {len(BUCKET_PATTERNS)}")
    print("-" * 60)
    
    # Create S3 client with profile
    try:
        session = boto3.Session(profile_name=AWS_PROFILE)
        s3_client = session.client('s3', region_name=AWS_REGION)
    except Exception as e:
        print(f"Error creating AWS session: {e}")
        print("Make sure the AWS profile 'scai_stage' is configured.")
        sys.exit(1)
    
    # Verify credentials
    try:
        sts_client = session.client('sts', region_name=AWS_REGION)
        identity = sts_client.get_caller_identity()
        print(f"Account ID: {identity.get('Account')}")
        print(f"User/Role: {identity.get('Arn')}")
        print("-" * 60)
    except Exception as e:
        print(f"Error verifying credentials: {e}")
        sys.exit(1)
    
    # Resolve patterns to actual bucket names
    bucket_names = resolve_bucket_patterns(s3_client, BUCKET_PATTERNS)
    
    if not bucket_names:
        print("\nNo buckets found matching the patterns. Exiting.")
        sys.exit(0)
    
    print(f"\nTotal buckets to delete: {len(bucket_names)}")
    
    # Confirm deletion
    print("\n⚠️  WARNING: This will permanently delete the following buckets:")
    for bucket in bucket_names:
        print(f"  - {bucket}")
    
    response = input("\nAre you sure you want to proceed? (yes/no): ")
    if response.lower() != 'yes':
        print("Deletion cancelled.")
        sys.exit(0)
    
    print("\nStarting bucket deletion...")
    print("=" * 60)
    
    success_count = 0
    failed_buckets = []
    
    for i, bucket_name in enumerate(bucket_names, 1):
        print(f"\n[{i}/{len(bucket_names)}] Processing bucket: {bucket_name}")
        
        # First, delete all contents
        if delete_bucket_contents(s3_client, bucket_name):
            # Then delete the bucket
            if delete_bucket(s3_client, bucket_name):
                success_count += 1
            else:
                failed_buckets.append(bucket_name)
        else:
            failed_buckets.append(bucket_name)
    
    # Summary
    print("\n" + "=" * 60)
    print("DELETION SUMMARY")
    print("=" * 60)
    print(f"Successfully deleted: {success_count}/{len(bucket_names)} buckets")
    
    if failed_buckets:
        print(f"\nFailed buckets ({len(failed_buckets)}):")
        for bucket in failed_buckets:
            print(f"  - {bucket}")
        sys.exit(1)
    else:
        print("\n✓ All buckets deleted successfully!")


if __name__ == "__main__":
    main()

