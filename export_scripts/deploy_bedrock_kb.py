#!/usr/bin/env python3
"""Deploy AWS Bedrock Knowledge Bases with S3 integration and KMS encryption.

This script deploys Bedrock Knowledge Bases from configurations in
scripts/resources/bedrock_kb/ using AWS CLI.

It supports:
- Multiple knowledge base instances (ocio, ofos, oft)
- S3 data source integration with KMS encryption
- Environment-specific configurations
- AWS profile and region selection

Usage (PowerShell):
    python scripts/deploy_bedrock_kb.py `
        --profile ocfo_test `
        --region us-east-1 `
        --kms-key-ocio arn:aws:kms:us-east-1:123456789012:key/abc123 `
        --kms-key-ofos arn:aws:kms:us-east-1:123456789012:key/def456 `
        --kms-key-oft arn:aws:kms:us-east-1:123456789012:key/ghi789 `
        --storage-config '{\"type\":\"S3_VECTORS\"}'
    
    Or on a single line:
    python scripts/deploy_bedrock_kb.py --profile ocfo_test --region us-east-1 --kms-key-ocio arn:aws:kms:us-east-1:123456789012:key/abc123 --kms-key-ofos arn:aws:kms:us-east-1:123456789012:key/def456 --kms-key-oft arn:aws:kms:us-east-1:123456789012:key/ghi789 --storage-config '{\"type\":\"S3_VECTORS\"}'
    
    Note: The script will automatically deploy ALL KB instances found in
    scripts/resources/bedrock_kb/ (ocio, ofos, oft). The --env parameter
    is optional and only used for IAM role name lookup.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def run_aws_cli(
    args: List[str],
    profile: Optional[str] = None,
    region: Optional[str] = None,
    check: bool = True,
) -> Dict[str, Any]:
    """Run AWS CLI command and return JSON output."""
    cmd = ["aws"]
    if profile:
        cmd.extend(["--profile", profile])
    if region:
        cmd.extend(["--region", region])
    cmd.extend(args)
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=check,
        )
        if result.stdout.strip():
            return json.loads(result.stdout)
        return {}
    except subprocess.CalledProcessError as e:
        print(f"Error running AWS CLI: {' '.join(cmd)}", file=sys.stderr)
        print(f"Error: {e.stderr}", file=sys.stderr)
        if check:
            raise
        return {}
    except json.JSONDecodeError as e:
        print(f"Failed to parse JSON output: {e}", file=sys.stderr)
        print(f"Output: {result.stdout}", file=sys.stderr)
        raise


def find_kb_by_name(
    profile: Optional[str],
    region: str,
    kb_name: str,
) -> Optional[Dict[str, Any]]:
    """Find a knowledge base by name."""
    try:
        result = run_aws_cli(
            ["bedrock-agent", "list-knowledge-bases"],
            profile=profile,
            region=region,
            check=False,
        )
        summaries = result.get("knowledgeBaseSummaries", [])
        for kb in summaries:
            if kb.get("name") == kb_name:
                # Get full details
                kb_id = kb.get("knowledgeBaseId")
                if kb_id:
                    return run_aws_cli(
                        ["bedrock-agent", "get-knowledge-base", "--knowledge-base-id", kb_id],
                        profile=profile,
                        region=region,
                        check=False,
                    ).get("knowledgeBase")
        return None
    except Exception as e:
        print(f"Error finding KB {kb_name}: {e}", file=sys.stderr)
        return None


def wait_for_kb_active(
    profile: Optional[str],
    region: str,
    kb_id: str,
    max_wait: int = 600,
) -> bool:
    """Wait for knowledge base to become active."""
    print(f"    Waiting for KB {kb_id} to become active...")
    start_time = time.time()
    while time.time() - start_time < max_wait:
        try:
            result = run_aws_cli(
                ["bedrock-agent", "get-knowledge-base", "--knowledge-base-id", kb_id],
                profile=profile,
                region=region,
                check=False,
            )
            kb = result.get("knowledgeBase", {})
            status = kb.get("status")
            
            if status == "ACTIVE":
                print(f"    KB {kb_id} is now ACTIVE")
                return True
            elif status == "FAILED":
                print(f"    KB {kb_id} is FAILED", file=sys.stderr)
                return False
            
            print(f"    KB status: {status}, waiting...")
            time.sleep(10)
        except Exception as e:
            print(f"    Error checking KB status: {e}", file=sys.stderr)
            time.sleep(10)
    
    print(f"    Timeout waiting for KB {kb_id} to become active", file=sys.stderr)
    return False


def find_data_source_by_name(
    profile: Optional[str],
    region: str,
    kb_id: str,
    ds_name: str,
) -> Optional[Dict[str, Any]]:
    """Find a data source by name."""
    try:
        result = run_aws_cli(
            [
                "bedrock-agent",
                "list-data-sources",
                "--knowledge-base-id",
                kb_id,
            ],
            profile=profile,
            region=region,
            check=False,
        )
        summaries = result.get("dataSourceSummaries", [])
        for ds in summaries:
            if ds.get("name") == ds_name:
                ds_id = ds.get("dataSourceId")
                if ds_id:
                    return run_aws_cli(
                        [
                            "bedrock-agent",
                            "get-data-source",
                            "--knowledge-base-id",
                            kb_id,
                            "--data-source-id",
                            ds_id,
                        ],
                        profile=profile,
                        region=region,
                        check=False,
                    ).get("dataSource")
        return None
    except Exception as e:
        print(f"Error finding data source {ds_name}: {e}", file=sys.stderr)
        return None


def get_iam_role_arn(
    profile: Optional[str],
    region: str,
    role_name: str,
) -> Optional[str]:
    """Get IAM role ARN by name."""
    try:
        result = run_aws_cli(
            ["iam", "get-role", "--role-name", role_name],
            profile=profile,
            region=region,
            check=False,
        )
        role = result.get("Role", {})
        return role.get("Arn")
    except Exception as e:
        print(f"Error getting IAM role {role_name}: {e}", file=sys.stderr)
        return None


def get_account_id(
    profile: Optional[str],
    region: str,
) -> Optional[str]:
    """Get AWS account ID."""
    try:
        result = run_aws_cli(
            ["sts", "get-caller-identity"],
            profile=profile,
            region=region,
            check=False,
        )
        return result.get("Account")
    except Exception as e:
        print(f"Error getting account ID: {e}", file=sys.stderr)
        return None


def list_s3_vector_buckets(
    profile: Optional[str],
    region: str,
) -> List[Dict[str, Any]]:
    """List all S3 vector buckets."""
    try:
        result = run_aws_cli(
            ["s3vectors", "list-vector-buckets"],
            profile=profile,
            region=region,
            check=False,
        )
        return result.get("vectorBuckets", [])
    except Exception as e:
        print(f"    [S3Vectors] Error listing buckets: {e}", file=sys.stderr)
        return []


def verify_s3_vector_bucket_exists(
    profile: Optional[str],
    region: str,
    bucket_name: str,
) -> bool:
    """Verify if an S3 vector bucket exists by listing buckets."""
    buckets = list_s3_vector_buckets(profile, region)
    for bucket in buckets:
        if bucket.get("vectorBucketName") == bucket_name:
            return True
    return False


def ensure_s3_vectors_bucket_and_index(
    profile: Optional[str],
    region: str,
    kb_name: str,
    account_id: str,
) -> Optional[str]:
    """Create or get S3 Vectors bucket and index. Returns indexArn."""
    # Extract project name from KB name (e.g., "knowledge-base-oft-test" -> "oft")
    kb_name_lower = kb_name.lower()
    project_name = None
    for proj in ["oft", "ocio", "ofos", "otr"]:
        if proj in kb_name_lower:
            project_name = proj
            break
    
    if not project_name:
        # Fallback: use sanitized KB name
        project_name = kb_name[:20].replace('_', '-').replace(' ', '-').lower()
    
    # Use consistent naming: bedrock-kb-{project}-test
    vector_bucket_name = f"bedrock-kb-{project_name}-test"
    vector_index_name = "bedrock-kb-index"
    
    # Check if bucket exists first
    print(f"    [S3Vectors] Checking if vector bucket exists: {vector_bucket_name}")
    bucket_exists = verify_s3_vector_bucket_exists(profile, region, vector_bucket_name)
    
    vector_bucket_arn = None
    if bucket_exists:
        print(f"    [S3Vectors] Bucket already exists: {vector_bucket_name}")
        vector_bucket_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}"
    else:
        # Create S3 Vectors bucket
        print(f"    [S3Vectors] Creating vector bucket: {vector_bucket_name}")
        try:
            bucket_resp = run_aws_cli(
                ["s3vectors", "create-vector-bucket", "--vector-bucket-name", vector_bucket_name],
                profile=profile,
                region=region,
                check=True,
            )
            vector_bucket_arn = bucket_resp.get("vectorBucketArn")
            if vector_bucket_arn:
                print(f"    [S3Vectors] Successfully created bucket: {vector_bucket_name}")
            else:
                # Fallback: construct ARN
                vector_bucket_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}"
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr if hasattr(e, 'stderr') else str(e)
            if "BucketAlreadyExists" in error_msg or "already exists" in error_msg.lower() or "ConflictException" in error_msg:
                # Bucket exists, construct ARN
                vector_bucket_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}"
                print(f"    [S3Vectors] Bucket already exists (from error): {vector_bucket_name}")
            else:
                print(f"    [S3Vectors] Error creating bucket: {error_msg}", file=sys.stderr)
                raise
        except Exception as e:
            error_msg = str(e)
            if "BucketAlreadyExists" in error_msg or "already exists" in error_msg.lower() or "ConflictException" in error_msg:
                # Bucket exists, construct ARN
                vector_bucket_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}"
                print(f"    [S3Vectors] Bucket already exists (from exception): {vector_bucket_name}")
            else:
                print(f"    [S3Vectors] Error creating bucket: {e}", file=sys.stderr)
                raise
    
    # Create index in the bucket (idempotent - will fail if exists)
    # Using dimension 1536 for amazon.titan-embed-text-v1
    print(f"    [S3Vectors] Ensuring vector index: {vector_index_name}")
    index_arn = None
    try:
        index_resp = run_aws_cli(
            [
                "s3vectors", "create-index",
                "--vector-bucket-name", vector_bucket_name,
                "--index-name", vector_index_name,
                "--data-type", "float32",
                "--dimension", "1536",
                "--distance-metric", "cosine"
            ],
            profile=profile,
            region=region,
            check=True,
        )
        index_arn = index_resp.get("indexArn")
        if index_arn:
            print(f"    [S3Vectors] Created index: {vector_index_name}")
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr if hasattr(e, 'stderr') else str(e)
        if "IndexAlreadyExists" in error_msg or "already exists" in error_msg.lower():
            # Index exists, construct ARN
            index_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}/index/{vector_index_name}"
            print(f"    [S3Vectors] Index already exists: {vector_index_name}")
        else:
            print(f"    [S3Vectors] Error creating index: {error_msg}", file=sys.stderr)
            raise
    except Exception as e:
        error_msg = str(e)
        if "IndexAlreadyExists" in error_msg or "already exists" in error_msg.lower():
            # Index exists, construct ARN
            index_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}/index/{vector_index_name}"
            print(f"    [S3Vectors] Index already exists: {vector_index_name}")
        else:
            print(f"    [S3Vectors] Error creating index: {e}", file=sys.stderr)
            raise
    
    if not index_arn:
        index_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}/index/{vector_index_name}"
    
    print(f"    [S3Vectors] Using indexArn: {index_arn}")
    return index_arn


def create_or_update_kb(
    profile: Optional[str],
    region: str,
    kb_config: Dict[str, Any],
    role_arn: str,
    storage_config: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Create or update a knowledge base. Returns (kb_id, kb_arn)."""
    kb_name = kb_config.get("knowledgeBaseName")
    if not kb_name:
        raise ValueError("KB config missing knowledgeBaseName")
    
    embedding_model_arn = kb_config.get("embeddingModelArn")
    if not embedding_model_arn:
        raise ValueError("KB config missing embeddingModelArn")
    
    # Check if KB exists
    existing = find_kb_by_name(profile, region, kb_name)
    
    kb_config_json = json.dumps({
        "type": "VECTOR",
        "vectorKnowledgeBaseConfiguration": {
            "embeddingModelArn": embedding_model_arn,
        },
    })
    
    if existing:
        kb_id = existing.get("knowledgeBaseId")
        print(f"  Updating existing KB: {kb_name} (ID: {kb_id})")
        
        existing_storage = existing.get("storageConfiguration", {})
        existing_storage_type = existing_storage.get("type")
        
        # Determine desired storage type (use provided or default to S3_VECTORS)
        desired_storage_type = "S3_VECTORS"
        if storage_config:
            desired_storage_type = storage_config.get("type", "S3_VECTORS")
        
        # Always ensure S3_VECTORS bucket/index exists if we want S3_VECTORS storage
        if desired_storage_type == "S3_VECTORS":
            account_id = get_account_id(profile, region)
            if not account_id:
                raise RuntimeError("Could not get AWS account ID")
            
            # Ensure bucket and index exist
            index_arn = ensure_s3_vectors_bucket_and_index(
                profile, region, kb_name, account_id
            )
            if not index_arn:
                raise RuntimeError("Could not create or get S3 Vectors index")
            
            # Check if KB already has S3_VECTORS configured correctly
            existing_index_arn = None
            if existing_storage_type == "S3_VECTORS":
                existing_index_arn = existing_storage.get("s3VectorsConfiguration", {}).get("indexArn")
            
            # AWS doesn't allow modifying storage configuration once created
            # So we only update if the storage type is different or missing
            if existing_storage_type != "S3_VECTORS":
                print(f"  Warning: KB has storage type '{existing_storage_type}', cannot change to S3_VECTORS")
                print(f"  AWS does not allow modifying storage configuration after creation")
                print(f"  S3 Vector bucket/index created: {index_arn}")
                # Use existing storage config
                final_storage_config = existing_storage
            elif not existing_index_arn:
                print(f"  KB has S3_VECTORS but missing indexArn, updating with: {index_arn}")
                final_storage_config = {
                    "type": "S3_VECTORS",
                    "s3VectorsConfiguration": {"indexArn": index_arn}
                }
            elif existing_index_arn != index_arn:
                print(f"  Warning: KB has different indexArn ({existing_index_arn}), cannot change")
                print(f"  AWS does not allow modifying storage configuration after creation")
                print(f"  New S3 Vector bucket/index created: {index_arn}")
                # Use existing storage config
                final_storage_config = existing_storage
            else:
                print(f"  KB already configured with S3_VECTORS storage (indexArn: {index_arn})")
                # Use existing storage config to avoid unnecessary update
                final_storage_config = existing_storage
        else:
            # For non-S3_VECTORS storage, use provided config or existing
            if storage_config and storage_config.get("type") == existing_storage_type:
                final_storage_config = storage_config
            else:
                final_storage_config = existing_storage
                if not final_storage_config:
                    final_storage_config = storage_config if storage_config else {"type": "S3_VECTORS"}
        
        # AWS requires storage-configuration to be provided even when updating
        # We always include it, but AWS will reject if we try to change storage type
        storage_config_json = json.dumps(final_storage_config)
        
        # Build update command - always include storage-configuration
        update_cmd = [
            "bedrock-agent",
            "update-knowledge-base",
            "--knowledge-base-id",
            kb_id,
            "--name",
            kb_name,
            "--role-arn",
            role_arn,
            "--knowledge-base-configuration",
            kb_config_json,
            "--storage-configuration",
            storage_config_json,
        ]
        
        result = run_aws_cli(
            update_cmd,
            profile=profile,
            region=region,
        )
        
        kb = result.get("knowledgeBase", {})
        kb_arn = kb.get("knowledgeBaseArn")
        
        if not wait_for_kb_active(profile, region, kb_id):
            raise RuntimeError(f"KB {kb_id} did not become active after update")
        
        return kb_id, kb_arn
    else:
        print(f"  Creating new KB: {kb_name}")
        
        # Use provided storage config or default to S3_VECTORS for new KBs
        if storage_config is None:
            storage_config = {"type": "S3_VECTORS"}
        
        # For S3_VECTORS, ensure bucket and index exist, and add indexArn to config
        if storage_config.get("type") == "S3_VECTORS":
            if "s3VectorsConfiguration" not in storage_config:
                # Need to create bucket and index
                account_id = get_account_id(profile, region)
                if not account_id:
                    raise RuntimeError("Could not get AWS account ID")
                
                index_arn = ensure_s3_vectors_bucket_and_index(
                    profile, region, kb_name, account_id
                )
                if not index_arn:
                    raise RuntimeError("Could not create or get S3 Vectors index")
                
                storage_config["s3VectorsConfiguration"] = {"indexArn": index_arn}
        
        storage_config_json = json.dumps(storage_config)
        
        # Retry logic for IAM eventual consistency
        last_exc = None
        for attempt in range(1, 11):
            try:
                result = run_aws_cli(
                    [
                        "bedrock-agent",
                        "create-knowledge-base",
                        "--name",
                        kb_name,
                        "--role-arn",
                        role_arn,
                        "--knowledge-base-configuration",
                        kb_config_json,
                        "--storage-configuration",
                        storage_config_json,
                    ],
                    profile=profile,
                    region=region,
                )
                last_exc = None
                break
            except Exception as exc:
                msg = str(exc)
                if "ValidationException" in msg and "unable to assume the given role" in msg.lower():
                    wait_s = min(5 * attempt, 30)
                    print(f"    [WAIT] Bedrock couldn't assume role yet; retrying in {wait_s}s (attempt {attempt}/10)...")
                    time.sleep(wait_s)
                    last_exc = exc
                    continue
                raise
        
        if last_exc is not None:
            raise last_exc
        
        kb = result.get("knowledgeBase", {})
        kb_id = kb.get("knowledgeBaseId")
        kb_arn = kb.get("knowledgeBaseArn")
        
        if not kb_id or not kb_arn:
            raise RuntimeError(f"create-knowledge-base did not return id/arn: {result}")
        
        if not wait_for_kb_active(profile, region, kb_id):
            raise RuntimeError(f"KB {kb_id} did not become active after creation")
        
        return kb_id, kb_arn


def create_or_update_data_source(
    profile: Optional[str],
    region: str,
    kb_id: str,
    ds_config: Dict[str, Any],
    kms_key_arn: Optional[str] = None,
) -> Optional[str]:
    """Create or update a data source. Returns data_source_id."""
    ds_name = ds_config.get("dataSourceName")
    if not ds_name:
        raise ValueError("Data source config missing dataSourceName")
    
    bucket_name = ds_config.get("bucketName")
    if not bucket_name:
        raise ValueError("Data source config missing bucketName")
    
    prefixes = ds_config.get("prefixes", [])
    
    bucket_arn = f"arn:aws:s3:::{bucket_name}"
    
    s3_config = {
        "type": "S3",
        "s3Configuration": {
            "bucketArn": bucket_arn,
        },
    }
    
    # Only include inclusionPrefixes if provided and not empty
    if prefixes:
        s3_config["s3Configuration"]["inclusionPrefixes"] = prefixes
    
    ds_config_json = json.dumps(s3_config)
    
    # Build encryption config if KMS key provided
    encryption_config_json = None
    if kms_key_arn:
        encryption_config_json = json.dumps({
            "kmsKeyArn": kms_key_arn,
        })
    
    # Check if data source exists
    existing = find_data_source_by_name(profile, region, kb_id, ds_name)
    
    if existing:
        ds_id = existing.get("dataSourceId")
        print(f"    Updating existing data source: {ds_name} (ID: {ds_id})")
        
        cmd = [
            "bedrock-agent",
            "update-data-source",
            "--knowledge-base-id",
            kb_id,
            "--data-source-id",
            ds_id,
            "--name",
            ds_name,
            "--data-source-configuration",
            ds_config_json,
        ]
        
        if encryption_config_json:
            cmd.extend(["--server-side-encryption-configuration", encryption_config_json])
        
        result = run_aws_cli(cmd, profile=profile, region=region)
        ds = result.get("dataSource", {})
        return ds.get("dataSourceId")
    else:
        print(f"    Creating new data source: {ds_name}")
        
        cmd = [
            "bedrock-agent",
            "create-data-source",
            "--knowledge-base-id",
            kb_id,
            "--name",
            ds_name,
            "--data-source-configuration",
            ds_config_json,
        ]
        
        if encryption_config_json:
            cmd.extend(["--server-side-encryption-configuration", encryption_config_json])
        
        result = run_aws_cli(cmd, profile=profile, region=region)
        ds = result.get("dataSource", {})
        ds_id = ds.get("dataSourceId")
        
        if not ds_id:
            raise RuntimeError(f"create-data-source did not return dataSourceId: {result}")
        
        return ds_id


def get_instance_from_kb_name(kb_name: str) -> Optional[str]:
    """Extract instance name (ocio, ofos, oft) from KB name."""
    kb_name_lower = kb_name.lower()
    for instance in ["ocio", "ofos", "oft"]:
        if instance in kb_name_lower:
            return instance
    return None


def load_kb_configs(resources_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Load all KB configurations from resources directory."""
    kb_configs = {}
    bedrock_kb_dir = resources_dir / "bedrock_kb"
    
    if not bedrock_kb_dir.exists():
        raise FileNotFoundError(f"Bedrock KB directory not found: {bedrock_kb_dir}")
    
    for kb_dir in bedrock_kb_dir.iterdir():
        if not kb_dir.is_dir():
            continue
        
        kb_json_path = kb_dir / "kb.json"
        ds_json_path = kb_dir / "datasource_s3.json"
        
        if not kb_json_path.exists():
            print(f"Warning: {kb_json_path} not found, skipping {kb_dir.name}", file=sys.stderr)
            continue
        
        if not ds_json_path.exists():
            print(f"Warning: {ds_json_path} not found, skipping {kb_dir.name}", file=sys.stderr)
            continue
        
        with open(kb_json_path, "r", encoding="utf-8") as f:
            kb_config = json.load(f)
        
        with open(ds_json_path, "r", encoding="utf-8") as f:
            ds_config = json.load(f)
        
        instance = get_instance_from_kb_name(kb_config.get("knowledgeBaseName", ""))
        if instance:
            kb_configs[instance] = {
                "kb": kb_config,
                "ds": ds_config,
            }
        else:
            print(f"Warning: Could not determine instance for KB {kb_dir.name}, skipping", file=sys.stderr)
    
    return kb_configs


def main():
    parser = argparse.ArgumentParser(
        description="Deploy Bedrock Knowledge Bases with S3 integration and KMS encryption",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    
    parser.add_argument(
        "--env",
        help="Environment name (e.g., ocio-aws-test). Used for IAM role lookup. If not provided, will try to extract from KB names.",
    )
    
    parser.add_argument(
        "--profile",
        required=True,
        help="AWS CLI profile name",
    )
    
    parser.add_argument(
        "--region",
        required=True,
        help="AWS region (e.g., us-east-1)",
    )
    
    parser.add_argument(
        "--kms-key-ocio",
        help="KMS key ARN for OCIO instance",
    )
    
    parser.add_argument(
        "--kms-key-ofos",
        help="KMS key ARN for OFOS instance",
    )
    
    parser.add_argument(
        "--kms-key-oft",
        help="KMS key ARN for OFT instance",
    )
    
    parser.add_argument(
        "--storage-config",
        help="Storage configuration JSON string (e.g., '{\"type\":\"S3_VECTORS\"}') or path to JSON file",
    )
    
    parser.add_argument(
        "--resources-dir",
        type=Path,
        default=Path(__file__).parent / "resources",
        help="Path to resources directory (default: scripts/resources)",
    )
    
    args = parser.parse_args()
    
    # Map KMS keys by instance
    kms_keys = {}
    if args.kms_key_ocio:
        kms_keys["ocio"] = args.kms_key_ocio
    if args.kms_key_ofos:
        kms_keys["ofos"] = args.kms_key_ofos
    if args.kms_key_oft:
        kms_keys["oft"] = args.kms_key_oft
    
    # Parse storage configuration
    storage_config = None
    if args.storage_config:
        storage_config_path = Path(args.storage_config)
        if storage_config_path.exists():
            with open(storage_config_path, "r", encoding="utf-8") as f:
                storage_config = json.load(f)
        else:
            # Try parsing as JSON string
            try:
                storage_config = json.loads(args.storage_config)
            except json.JSONDecodeError as e:
                print(f"Error parsing storage-config: {e}", file=sys.stderr)
                sys.exit(1)
    
    # Load KB configurations
    print(f"Loading KB configurations from {args.resources_dir}")
    kb_configs = load_kb_configs(args.resources_dir)
    
    if not kb_configs:
        print("No KB configurations found!", file=sys.stderr)
        sys.exit(1)
    
    print(f"Found {len(kb_configs)} KB configuration(s): {', '.join(kb_configs.keys())}")
    
    # Determine environment if not provided
    env = args.env
    if not env:
        # Try to extract from KB names or use a default pattern
        # KB names are like "knowledge-base-ocio-test", "knowledge-base-ofos-test", etc.
        sample_kb_name = list(kb_configs.values())[0]["kb"].get("knowledgeBaseName", "")
        if "test" in sample_kb_name.lower():
            env = "test"
        else:
            env = "dev"  # Default fallback
        print(f"Environment not specified, using: {env}")
    
    # Deploy each KB
    for instance, configs in kb_configs.items():
        kb_config = configs["kb"]
        ds_config = configs["ds"]
        kb_name = kb_config.get("knowledgeBaseName")
        
        print(f"\n{'='*60}")
        print(f"Deploying KB for instance: {instance}")
        print(f"KB Name: {kb_name}")
        print(f"{'='*60}")
        
        # Get IAM role ARN
        role_logical_name = kb_config.get("roleLogicalName")
        if not role_logical_name:
            print(f"  Error: KB config missing roleLogicalName", file=sys.stderr)
            continue
        
        # Extract role name from logical name
        # Format: bedrock_kb_amazonbedrockexecutionroleforknowledgebase_{instance}_{env}_{instance}
        # We need to construct the actual role name
        role_name_parts = role_logical_name.split("_")
        
        # Try different role name patterns
        role_name_candidates = [
            role_logical_name,  # Try the logical name as-is
            "_".join(role_name_parts[2:]),  # Skip "bedrock_kb" prefix
            f"bedrock-kb-{instance}-role",
        ]
        
        # Add environment-based patterns if env is available
        if env:
            role_name_candidates.append(
                f"AmazonBedrockExecutionRoleForKnowledgeBase_{instance}_{env.replace('-', '_')}_{instance}"
            )
        
        # Also try with environment variations
        env_variations = []
        if env:
            env_variations.extend([
                env,
                env.replace("-", "_"),
                env.replace("-", ""),
            ])
        # Also try common environment patterns
        env_variations.extend([
            f"{instance}-aws-test",
            f"{instance}-aws-dev",
            "test",
            "dev",
        ])
        for env_var in env_variations:
            role_name_candidates.extend([
                f"AmazonBedrockExecutionRoleForKnowledgeBase_{instance}_{env_var}_{instance}",
                f"bedrock_kb_amazonbedrockexecutionroleforknowledgebase_{instance}_{env_var}_{instance}",
            ])
        
        role_arn = None
        for candidate in role_name_candidates:
            role_arn = get_iam_role_arn(args.profile, args.region, candidate)
            if role_arn:
                print(f"  Found IAM role: {candidate}")
                break
        
        if not role_arn:
            print(f"  Error: Could not find IAM role for {role_logical_name}", file=sys.stderr)
            print(f"  Tried: {', '.join(role_name_candidates[:5])}...", file=sys.stderr)
            continue
        
        print(f"  Using IAM role: {role_arn}")
        
        # Create or update KB
        try:
            kb_id, kb_arn = create_or_update_kb(
                args.profile,
                args.region,
                kb_config,
                role_arn,
                storage_config,
            )
            
            if not kb_id or not kb_arn:
                print(f"  Error: Failed to create/update KB", file=sys.stderr)
                continue
            
            print(f"  KB ID: {kb_id}")
            print(f"  KB ARN: {kb_arn}")
            
            # Create or update data source
            kms_key_arn = kms_keys.get(instance)
            if kms_key_arn:
                print(f"  Using KMS key: {kms_key_arn}")
            else:
                print(f"  Warning: No KMS key provided for {instance}, data source will use default encryption")
            
            ds_id = create_or_update_data_source(
                args.profile,
                args.region,
                kb_id,
                ds_config,
                kms_key_arn,
            )
            
            if ds_id:
                print(f"  Data Source ID: {ds_id}")
                print(f"  ✓ Successfully deployed KB and data source for {instance}")
            else:
                print(f"  Error: Failed to create/update data source", file=sys.stderr)
        
        except Exception as e:
            print(f"  Error deploying KB for {instance}: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()
            continue
    
    print(f"\n{'='*60}")
    print("Deployment complete!")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()

