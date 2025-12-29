#!/usr/bin/env python3
"""
Script to delete CloudFormation stacks in proper dependency order.

This script deletes stacks in reverse dependency order to avoid dependency conflicts:
1. flows (depend on modules, lex-bots, queues, etc.)
2. modules (depend on external-refs, lex-bots, etc.)
3. external-refs
4. lex-bots
5. queues, lambda, hours, inqueue
6. instance-params, ddb
7. pipeline

Within each phase, stacks are grouped by project (ocio, ofos, otr, oft) and deleted
in parallel since projects have no dependencies between them. Stacks within the same
project are deleted sequentially to avoid rate limiting.

Usage:
    python delete_cloudformation_stacks.py [--dry-run] [--region REGION] [--profile PROFILE]
"""

import boto3
import sys
import argparse
import time
from typing import List, Dict, Optional
from botocore.exceptions import ClientError
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# Default AWS Configuration
AWS_REGION = "us-east-1"
AWS_PROFILE = None  # Will use default profile if not specified

# Stack deletion order (from most dependent to least dependent)
# Stacks are grouped by type and deleted in batches
STACK_DELETION_ORDER = [
    # Phase 1: Flows (highest level, depend on everything)
    "flows",
    
    # Phase 2: Modules (depend on external-refs, lex-bots, etc.)
    "modules",
    
    # Phase 3: External references
    "external-refs",
    
    # Phase 4: Lex bots
    "lex-bots",
    
    # Phase 5: Queues, Lambda, Hours, InQueue (may be independent)
    "queues",
    "lambda",
    "hours",
    "inqueue",
    
    # Phase 6: Instance params and DynamoDB
    "instance-params",
    "ddb",
    
    # Phase 7: Pipeline (foundational)
    "pipeline",
]

# All stacks to delete (extracted from user input)
ALL_STACKS = [
    "ocio-aws-dev-connect-resources-flows",
    "ofos-aws-dev-connect-resources-flows",
    "oft-aws-dev-connect-resources-modules",
    "ocio-aws-dev-connect-resources-modules",
    "ofos-aws-dev-connect-resources-modules",
    "oft-aws-dev-connect-resources-external-refs",
    "ocio-aws-dev-connect-resources-external-refs",
    "ofos-aws-dev-connect-resources-external-refs",
    "ofos-aws-dev-connect-resources-lex-bots",
    "ocio-aws-dev-connect-resources-lex-bots",
    "oft-aws-dev-connect-resources-lex-bots",
    "oft-aws-dev-connect-resources-queues",
    "otr-aws-dev-connect-resources-flows",
    "oft-aws-dev-connect-resources-lambda",
    "oft-aws-dev-connect-resources-hours",
    "oft-aws-dev-connect-resources-inqueue",
    "otr-aws-dev-connect-resources-external-refs",
    "ofos-aws-dev-connect-resources-queues",
    "oft-aws-dev-deploy-oft-aws-dev-instance-params",
    "oft-aws-dev-connect-resources-ddb",
    "otr-aws-dev-connect-resources-lex-bots",
    "otr-aws-dev-connect-resources-queues",
    "ofos-aws-dev-connect-resources-lambda",
    "ofos-aws-dev-connect-resources-inqueue",
    "ofos-aws-dev-connect-resources-hours",
    "ocio-aws-dev-connect-resources-queues",
    "otr-aws-dev-connect-resources-lambda",
    "otr-aws-dev-connect-resources-inqueue",
    "otr-aws-dev-connect-resources-hours",
    "ofos-aws-dev-connect-resources-ddb",
    "ofos-aws-dev-deploy-ofos-aws-dev-instance-params",
    "otr-aws-dev-connect-resources-ddb",
    "otr-aws-dev-deploy-otr-aws-dev-instance-params",
    "ocio-aws-dev-connect-resources-lambda",
    "ocio-aws-dev-connect-resources-inqueue",
    "ocio-aws-dev-connect-resources-hours",
    "ocio-aws-dev-connect-resources-ddb",
    "ocio-aws-dev-deploy-ocio-aws-dev-instance-params",
    "oft-aws-dev-connect-resources-pipeline",
    "ofos-aws-dev-connect-resources-pipeline",
    "otr-aws-dev-connect-resources-pipeline",
    "ocio-aws-dev-connect-resources-pipeline",
]


def extract_project_name(stack_name: str) -> str:
    """Extract project name (ocio, ofos, otr, oft) from stack name."""
    if stack_name.startswith("ocio-"):
        return "ocio"
    elif stack_name.startswith("ofos-"):
        return "ofos"
    elif stack_name.startswith("otr-"):
        return "otr"
    elif stack_name.startswith("oft-"):
        return "oft"
    else:
        return "unknown"


def categorize_stack(stack_name: str) -> str:
    """Categorize a stack by its type based on naming pattern."""
    if "flows" in stack_name:
        return "flows"
    elif "modules" in stack_name:
        return "modules"
    elif "external-refs" in stack_name:
        return "external-refs"
    elif "lex-bots" in stack_name:
        return "lex-bots"
    elif "queues" in stack_name:
        return "queues"
    elif "lambda" in stack_name:
        return "lambda"
    elif "hours" in stack_name:
        return "hours"
    elif "inqueue" in stack_name:
        return "inqueue"
    elif "instance-params" in stack_name:
        return "instance-params"
    elif "ddb" in stack_name:
        return "ddb"
    elif "pipeline" in stack_name:
        return "pipeline"
    else:
        return "unknown"


def organize_stacks_by_phase(stacks: List[str]) -> Dict[str, List[str]]:
    """Organize stacks by deletion phase."""
    organized = {}
    for phase in STACK_DELETION_ORDER:
        organized[phase] = []
    
    for stack in stacks:
        category = categorize_stack(stack)
        if category in organized:
            organized[category].append(stack)
        else:
            if "unknown" not in organized:
                organized["unknown"] = []
            organized["unknown"].append(stack)
    
    return organized


def get_stack_status(cf_client, stack_name: str) -> Optional[str]:
    """Get the current status of a CloudFormation stack."""
    try:
        response = cf_client.describe_stacks(StackName=stack_name)
        if response.get('Stacks'):
            return response['Stacks'][0]['StackStatus']
        return None
    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == 'ValidationError' and 'does not exist' in str(e):
            return 'DOES_NOT_EXIST'
        return None


def wait_for_stack_deletion(cf_client, stack_name: str, timeout: int = 3600) -> bool:
    """
    Wait for a stack deletion to complete.
    
    Args:
        cf_client: Boto3 CloudFormation client
        stack_name: Name of the stack
        timeout: Maximum time to wait in seconds (default: 3600)
    
    Returns:
        True if deletion completed successfully, False otherwise
    """
    start_time = time.time()
    check_interval = 10  # Check every 10 seconds
    last_status_print = 0
    
    print(f"    ⏳ Waiting for stack '{stack_name}' to be deleted...")
    
    while True:
        elapsed = time.time() - start_time
        if elapsed > timeout:
            print(f"    ✗ Timeout waiting for stack '{stack_name}' to be deleted (>{timeout}s)")
            return False
        
        status = get_stack_status(cf_client, stack_name)
        
        if status is None or status == 'DOES_NOT_EXIST':
            print(f"    ✓ Stack '{stack_name}' deleted successfully")
            return True
        
        # Check for deletion failure
        if 'DELETE_FAILED' in status:
            print(f"    ✗ Stack '{stack_name}' deletion failed with status: {status}")
            return False
        
        if 'DELETE_COMPLETE' in status:
            print(f"    ✓ Stack '{stack_name}' deleted successfully")
            return True
        
        # Still in progress - print status every 30 seconds
        if int(elapsed) - last_status_print >= 30:
            print(f"    ⏳ Stack '{stack_name}' status: {status} (elapsed: {int(elapsed)}s)")
            last_status_print = int(elapsed)
        
        time.sleep(check_interval)


def delete_stack(cf_client, stack_name: str, dry_run: bool = False, timeout: int = 3600) -> bool:
    """
    Delete a CloudFormation stack.
    
    Args:
        cf_client: Boto3 CloudFormation client
        stack_name: Name of the stack to delete
        dry_run: If True, only simulate deletion
        timeout: Maximum time to wait for deletion in seconds
    
    Returns:
        True if deletion completed successfully, False otherwise
    """
    if dry_run:
        print(f"    [DRY RUN] Would delete stack: {stack_name}")
        return True
    
    try:
        # Check if stack exists
        status = get_stack_status(cf_client, stack_name)
        if status is None or status == 'DOES_NOT_EXIST':
            print(f"    ⊘ Stack '{stack_name}' does not exist, skipping")
            return True
        
        # Check if stack is already being deleted
        if 'DELETE_IN_PROGRESS' in status:
            print(f"    ⚠ Stack '{stack_name}' is already being deleted, waiting...")
            return wait_for_stack_deletion(cf_client, stack_name, timeout=timeout)
        
        # Delete the stack
        print(f"    🗑️  Deleting stack: {stack_name}")
        cf_client.delete_stack(StackName=stack_name)
        
        # Wait for deletion to complete
        return wait_for_stack_deletion(cf_client, stack_name, timeout=timeout)
        
    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        error_message = e.response.get('Error', {}).get('Message', str(e))
        
        if error_code == 'ValidationError' and 'does not exist' in error_message:
            print(f"    ⊘ Stack '{stack_name}' does not exist, skipping")
            return True
        else:
            print(f"    ✗ Error deleting stack '{stack_name}': {e}")
            return False


def delete_stacks_in_phase(
    cf_client,
    phase_name: str,
    stacks: List[str],
    dry_run: bool = False,
    parallel: bool = False,
    timeout: int = 3600
) -> Dict[str, bool]:
    """
    Delete all stacks in a phase, grouped by project (ocio, ofos, otr, oft).
    Stacks from different projects are deleted in parallel since they have no dependencies.
    
    Args:
        cf_client: Boto3 CloudFormation client
        phase_name: Name of the deletion phase
        stacks: List of stack names to delete
        dry_run: If True, only simulate deletion
        parallel: Legacy parameter (kept for compatibility, now always parallel by project)
        timeout: Maximum time to wait for deletion in seconds
    
    Returns:
        Dictionary mapping stack names to success status
    """
    if not stacks:
        return {}
    
    print(f"\n{'='*80}")
    print(f"Phase: {phase_name.upper()}")
    print(f"Stacks to delete: {len(stacks)}")
    print(f"{'='*80}")
    
    # Group stacks by project
    stacks_by_project: Dict[str, List[str]] = {}
    for stack in stacks:
        project = extract_project_name(stack)
        if project not in stacks_by_project:
            stacks_by_project[project] = []
        stacks_by_project[project].append(stack)
    
    print(f"  Projects: {', '.join(sorted(stacks_by_project.keys()))}")
    for project, project_stacks in sorted(stacks_by_project.items()):
        print(f"    {project}: {len(project_stacks)} stack(s)")
    
    results = {}
    print_lock = threading.Lock()
    
    # Delete stacks from different projects in parallel
    # Each project's stacks are processed sequentially, but projects run in parallel
    def delete_project_stacks(project: str, proj_stacks: List[str]) -> Dict[str, bool]:
        """Delete all stacks for a project sequentially."""
        project_results = {}
        for i, stack in enumerate(proj_stacks, 1):
            with print_lock:
                print(f"\n  [{project}] [{i}/{len(proj_stacks)}] Processing: {stack}")
            project_results[stack] = delete_stack(cf_client, stack, dry_run, timeout=timeout)
            # Small delay between deletions within same project to avoid rate limiting
            if not dry_run and i < len(proj_stacks):
                time.sleep(1)
        return project_results
    
    with ThreadPoolExecutor(max_workers=len(stacks_by_project)) as executor:
        futures = {}
        
        for project, project_stacks in stacks_by_project.items():
            # Submit each project's deletion as a separate task
            future = executor.submit(delete_project_stacks, project, project_stacks)
            futures[future] = project
        
        # Collect results from all projects
        for future in as_completed(futures):
            try:
                project_results = future.result()
                results.update(project_results)
            except Exception as e:
                project_name = futures[future]
                with print_lock:
                    print(f"    ✗ Error deleting stacks for project '{project_name}': {e}")
    
    # Summary for this phase
    successful = sum(1 for success in results.values() if success)
    failed = len(results) - successful
    
    print(f"\n  Phase '{phase_name}' complete:")
    print(f"    ✓ Successful: {successful}")
    print(f"    ✗ Failed: {failed}")
    
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Delete CloudFormation stacks in proper dependency order"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run without actually deleting stacks"
    )
    parser.add_argument(
        "--region",
        default=AWS_REGION,
        help=f"AWS region (default: {AWS_REGION})"
    )
    parser.add_argument(
        "--profile",
        default=AWS_PROFILE,
        help="AWS profile to use (default: default profile)"
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="[DEPRECATED] Parallel deletion by project is now always enabled"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=3600,
        help="Timeout in seconds for waiting for stack deletion (default: 3600)"
    )
    args = parser.parse_args()
    
    # Create boto3 session
    try:
        session_kwargs = {"region_name": args.region}
        if args.profile:
            session_kwargs["profile_name"] = args.profile
        
        session = boto3.Session(**session_kwargs)
        cf_client = session.client('cloudformation', region_name=args.region)
        
        # Verify connection
        cf_client.describe_stacks()
        
    except Exception as e:
        print(f"Error creating AWS session: {e}")
        if args.profile:
            print(f"Make sure AWS profile '{args.profile}' is configured.")
        sys.exit(1)
    
    print("="*80)
    print("CloudFormation Stack Deletion Script")
    print("="*80)
    print(f"AWS Profile: {args.profile or 'default'}")
    print(f"Region: {args.region}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE DELETE'}")
    print(f"Total stacks: {len(ALL_STACKS)}")
    print("="*80)
    
    # Organize stacks by deletion phase
    organized_stacks = organize_stacks_by_phase(ALL_STACKS)
    
    print("\nDeletion order:")
    for phase in STACK_DELETION_ORDER:
        stacks_in_phase = organized_stacks.get(phase, [])
        if stacks_in_phase:
            print(f"  {phase}: {len(stacks_in_phase)} stacks")
    
    if organized_stacks.get("unknown"):
        print(f"  unknown: {len(organized_stacks['unknown'])} stacks")
        print(f"    ⚠ Warning: {len(organized_stacks['unknown'])} stacks could not be categorized")
    
    if not args.dry_run:
        response = input("\n⚠️  WARNING: This will DELETE CloudFormation stacks. Type 'yes' to continue: ")
        if response.lower() != 'yes':
            print("Aborted.")
            sys.exit(0)
    
    # Track overall results
    all_results = {}
    start_time = time.time()
    
    # Delete stacks phase by phase
    for phase in STACK_DELETION_ORDER:
        stacks_in_phase = organized_stacks.get(phase, [])
        if stacks_in_phase:
            phase_results = delete_stacks_in_phase(
                cf_client,
                phase,
                stacks_in_phase,
                args.dry_run,
                args.parallel,
                args.timeout
            )
            all_results.update(phase_results)
            
            # Wait a bit between phases to allow AWS to process
            if not args.dry_run and phase != STACK_DELETION_ORDER[-1]:
                print("\n  ⏳ Waiting 5 seconds before next phase...")
                time.sleep(5)
    
    # Handle unknown stacks
    if organized_stacks.get("unknown"):
        print("\n⚠️  Processing uncategorized stacks:")
        unknown_results = delete_stacks_in_phase(
            cf_client,
            "unknown",
            organized_stacks["unknown"],
            args.dry_run,
            args.parallel,
            args.timeout
        )
        all_results.update(unknown_results)
    
    # Print final summary
    elapsed_time = time.time() - start_time
    successful = sum(1 for success in all_results.values() if success)
    failed = len(all_results) - successful
    skipped = len(ALL_STACKS) - len(all_results)
    
    print("\n" + "="*80)
    print("FINAL SUMMARY")
    print("="*80)
    print(f"Total stacks processed: {len(all_results)}")
    print(f"  ✓ Successful deletions: {successful}")
    print(f"  ✗ Failed deletions: {failed}")
    print(f"  ⊘ Skipped (not found): {skipped}")
    print(f"Total time elapsed: {int(elapsed_time)} seconds")
    print("="*80)
    
    if failed > 0:
        print("\nFailed stacks:")
        for stack, success in all_results.items():
            if not success:
                print(f"  ✗ {stack}")
    
    if args.dry_run:
        print("\n⚠️  This was a DRY RUN. No stacks were actually deleted.")
        print("Run without --dry-run to perform actual deletions.")
    elif failed > 0:
        print("\n⚠️  Some stacks failed to delete. Check the CloudFormation console for details.")
        sys.exit(1)


if __name__ == "__main__":
    main()

