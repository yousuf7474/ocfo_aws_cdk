#!/usr/bin/env python3
"""Create Bedrock Knowledge Bases for production with S3 data sources.

Creates:
- ocio-sd-kb with document bucket ocio-servicedesk-kb-bucket
- oft-ccu-up-kb with document bucket oft-ccu-up-kb-bucket

Uses:
- AWS profile: ocfo_prod
- Region: us-east-1
- S3 KMS keys for encryption
- Default parsing strategy
"""

import json
import os
import subprocess
import sys
import tempfile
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
    except json.JSONDecodeError:
        return {}


def get_account_id(profile: Optional[str], region: str) -> Optional[str]:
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


def s3_bucket_exists(profile: Optional[str], region: str, bucket_name: str) -> bool:
    """Check if a general purpose S3 bucket exists."""
    try:
        run_aws_cli(
            ["s3api", "head-bucket", "--bucket", bucket_name],
            profile=profile,
            region=region,
            check=True,
        )
        return True
    except:
        return False


def create_general_purpose_s3_bucket(
    profile: Optional[str],
    region: str,
    bucket_name: str,
    kms_key_arn: Optional[str] = None,
) -> bool:
    """Create a general purpose S3 bucket for document storage with KMS encryption."""
    print(f"    [S3] Creating general purpose S3 bucket: {bucket_name}")
    
    if s3_bucket_exists(profile, region, bucket_name):
        print(f"    [S3] [OK] Bucket already exists: {bucket_name}")
        # Ensure encryption is set even if bucket exists
        if kms_key_arn:
            set_bucket_encryption(profile, region, bucket_name, kms_key_arn)
        return True
    
    try:
        # Create bucket - us-east-1 doesn't need LocationConstraint
        create_args = ["s3api", "create-bucket", "--bucket", bucket_name]
        if region != "us-east-1":
            create_args.extend(["--create-bucket-configuration", f"LocationConstraint={region}"])
        
        run_aws_cli(create_args, profile=profile, region=region, check=True)
        print(f"    [S3] [OK] Created bucket: {bucket_name}")
        
        # Block public access
        print(f"    [S3] Setting public access block...")
        public_access_config = {
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(public_access_config, f)
            pa_file = f.name
        try:
            run_aws_cli(
                ["s3api", "put-public-access-block", "--bucket", bucket_name,
                 "--public-access-block-configuration", f"file://{pa_file}"],
                profile=profile, region=region, check=False
            )
            print(f"    [S3] [OK] Public access blocked")
        finally:
            os.unlink(pa_file)
        
        # Enable versioning
        print(f"    [S3] Enabling versioning...")
        run_aws_cli(
            ["s3api", "put-bucket-versioning", "--bucket", bucket_name,
             "--versioning-configuration", "Status=Enabled"],
            profile=profile, region=region, check=False
        )
        print(f"    [S3] [OK] Versioning enabled")
        
        # Set KMS encryption
        if kms_key_arn:
            set_bucket_encryption(profile, region, bucket_name, kms_key_arn)
        
        return True
    except subprocess.CalledProcessError as e:
        if "BucketAlreadyOwnedByYou" in str(e.stderr):
            print(f"    [S3] [OK] Bucket already owned by you: {bucket_name}")
            if kms_key_arn:
                set_bucket_encryption(profile, region, bucket_name, kms_key_arn)
            return True
        print(f"    [S3] Error creating bucket: {e.stderr}", file=sys.stderr)
        return False
    except Exception as e:
        print(f"    [S3] Error creating bucket: {e}", file=sys.stderr)
        return False


def set_bucket_encryption(
    profile: Optional[str],
    region: str,
    bucket_name: str,
    kms_key_arn: str,
) -> bool:
    """Set KMS encryption on S3 bucket."""
    print(f"    [S3] Setting KMS encryption with key: {kms_key_arn[-20:]}...")
    encryption_config = {
        "Rules": [{
            "ApplyServerSideEncryptionByDefault": {
                "SSEAlgorithm": "aws:kms",
                "KMSMasterKeyID": kms_key_arn
            },
            "BucketKeyEnabled": True
        }]
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(encryption_config, f)
        enc_file = f.name
    try:
        run_aws_cli(
            ["s3api", "put-bucket-encryption", "--bucket", bucket_name,
             "--server-side-encryption-configuration", f"file://{enc_file}"],
            profile=profile, region=region, check=True
        )
        print(f"    [S3] [OK] KMS encryption enabled")
        return True
    except Exception as e:
        print(f"    [S3] Warning: Could not set encryption: {e}", file=sys.stderr)
        return False
    finally:
        os.unlink(enc_file)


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
        for kb in result.get("knowledgeBaseSummaries", []):
            if kb.get("name") == kb_name:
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
    max_wait: int = 300,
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
            status = result.get("knowledgeBase", {}).get("status")
            if status == "ACTIVE":
                print(f"    [OK] KB {kb_id} is ACTIVE")
                return True
            elif status == "FAILED":
                print(f"    [FAILED] KB {kb_id} FAILED", file=sys.stderr)
                return False
            print(f"    KB status: {status}, waiting...")
            time.sleep(10)
        except Exception as e:
            print(f"    Error checking KB status: {e}", file=sys.stderr)
            time.sleep(10)
    print(f"    Timeout waiting for KB to become active", file=sys.stderr)
    return False


def get_iam_role_arn(profile: Optional[str], region: str, role_name: str) -> Optional[str]:
    """Get IAM role ARN by name."""
    try:
        result = run_aws_cli(
            ["iam", "get-role", "--role-name", role_name],
            profile=profile,
            region=region,
            check=False,
        )
        return result.get("Role", {}).get("Arn")
    except:
        return None


def find_or_create_iam_role(
    profile: Optional[str],
    region: str,
    instance: str,
    account_id: str,
    resources_dir: Path,
) -> Optional[str]:
    """Find or create IAM role for KB."""
    # Try to find existing role
    role_candidates = [
        f"AmazonBedrockExecutionRoleForKnowledgeBase_{instance}_prod_{instance}",
        f"AmazonBedrockExecutionRoleForKnowledgeBase_{instance}_production_{instance}",
    ]
    
    for candidate in role_candidates:
        role_arn = get_iam_role_arn(profile, region, candidate)
        if role_arn:
            print(f"    Found existing IAM role: {candidate}")
            return role_arn
    
    # Create role from files
    role_file = resources_dir / "iam" / "roles" / f"bedrock_kb_amazonbedrockexecutionroleforknowledgebase_{instance}_prod_{instance}.role.json"
    policies_file = resources_dir / "iam" / "roles" / f"bedrock_kb_amazonbedrockexecutionroleforknowledgebase_{instance}_prod_{instance}.policies.json"
    
    if not role_file.exists() or not policies_file.exists():
        print(f"    Error: Role definition files not found for {instance}", file=sys.stderr)
        return None
    
    print(f"    Creating IAM role from files...")
    try:
        with open(role_file, "r") as f:
            role_def = json.load(f)
        with open(policies_file, "r") as f:
            policies_def = json.load(f)
        
        role_name = role_def.get("roleName")
        
        # Build assume role policy
        assume_role = role_def.get("assumeRole", {})
        assume_policy = {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": assume_role.get("servicePrincipals", ["bedrock.amazonaws.com"])[0]},
                "Action": "sts:AssumeRole"
            }]
        }
        if assume_role.get("conditions"):
            assume_policy["Statement"][0]["Condition"] = assume_role["conditions"]
        
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(assume_policy, f)
            policy_file = f.name
        
        try:
            # Create role
            result = run_aws_cli(
                ["iam", "create-role", "--role-name", role_name,
                 "--assume-role-policy-document", f"file://{policy_file}",
                 "--description", role_def.get("description", "")],
                profile=profile, region=region, check=True
            )
            role_arn = result.get("Role", {}).get("Arn")
            print(f"    [OK] Created role: {role_name}")
        except subprocess.CalledProcessError as e:
            if "EntityAlreadyExists" in str(e.stderr):
                role_arn = f"arn:aws:iam::{account_id}:role/{role_name}"
                print(f"    Role already exists: {role_name}")
            else:
                raise
        finally:
            import os
            os.unlink(policy_file)
        
        # Attach inline policies
        for policy in policies_def.get("inlinePolicies", []):
            policy_name = policy.get("policyName")
            statements = policy.get("statements", [])
            
            policy_doc = {"Version": "2012-10-17", "Statement": []}
            for stmt in statements:
                iam_stmt = {
                    "Effect": stmt.get("effect"),
                    "Action": stmt.get("actions", []),
                    "Resource": stmt.get("resources", [])
                }
                if stmt.get("sid"):
                    iam_stmt["Sid"] = stmt["sid"]
                if stmt.get("conditions"):
                    iam_stmt["Condition"] = stmt["conditions"]
                policy_doc["Statement"].append(iam_stmt)
            
            with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
                json.dump(policy_doc, f)
                pol_file = f.name
            
            try:
                run_aws_cli(
                    ["iam", "put-role-policy", "--role-name", role_name,
                     "--policy-name", policy_name, "--policy-document", f"file://{pol_file}"],
                    profile=profile, region=region, check=True
                )
                print(f"    [OK] Attached policy: {policy_name}")
            finally:
                import os
                os.unlink(pol_file)
        
        # Wait for role to propagate
        print(f"    Waiting for role to propagate...")
        time.sleep(10)
        
        return role_arn
    except Exception as e:
        print(f"    Error creating IAM role: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return None


def create_or_update_kb(
    profile: Optional[str],
    region: str,
    kb_name: str,
    role_arn: str,
    vector_bucket_name: str,
    account_id: str,
) -> Tuple[Optional[str], Optional[str]]:
    """Create or update a knowledge base with S3 Vectors storage."""
    embedding_model_arn = "arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v1"
    vector_index_name = "bedrock-kb-index"
    
    # Build index ARN for S3 Vectors
    index_arn = f"arn:aws:s3vectors:{region}:{account_id}:bucket/{vector_bucket_name}/index/{vector_index_name}"
    
    # Create S3 Vector bucket if needed
    print(f"    [S3Vectors] Ensuring vector bucket exists: {vector_bucket_name}")
    try:
        run_aws_cli(
            ["s3vectors", "create-vector-bucket", "--vector-bucket-name", vector_bucket_name],
            profile=profile, region=region, check=True
        )
        print(f"    [S3Vectors] [OK] Created vector bucket: {vector_bucket_name}")
    except subprocess.CalledProcessError as e:
        if "ConflictException" in str(e.stderr) or "already exists" in str(e.stderr).lower():
            print(f"    [S3Vectors] Vector bucket already exists: {vector_bucket_name}")
        else:
            print(f"    [S3Vectors] Error: {e.stderr}", file=sys.stderr)
    
    # Create index if needed
    print(f"    [S3Vectors] Ensuring vector index exists: {vector_index_name}")
    try:
        run_aws_cli(
            ["s3vectors", "create-index",
             "--vector-bucket-name", vector_bucket_name,
             "--index-name", vector_index_name,
             "--data-type", "float32",
             "--dimension", "1536",
             "--distance-metric", "cosine"],
            profile=profile, region=region, check=True
        )
        print(f"    [S3Vectors] [OK] Created index: {vector_index_name}")
    except subprocess.CalledProcessError as e:
        if "ConflictException" in str(e.stderr) or "already exists" in str(e.stderr).lower():
            print(f"    [S3Vectors] Index already exists: {vector_index_name}")
        else:
            print(f"    [S3Vectors] Error: {e.stderr}", file=sys.stderr)
    
    print(f"    Using index ARN: {index_arn}")
    
    # Build KB configuration
    kb_config = {
        "type": "VECTOR",
        "vectorKnowledgeBaseConfiguration": {
            "embeddingModelArn": embedding_model_arn,
        },
    }
    
    storage_config = {
        "type": "S3_VECTORS",
        "s3VectorsConfiguration": {"indexArn": index_arn}
    }
    
    # Check if KB exists
    existing = find_kb_by_name(profile, region, kb_name)
    
    # Write configs to temp files
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(kb_config, f)
        kb_cfg_file = f.name
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(storage_config, f)
        storage_cfg_file = f.name
    
    try:
        if existing:
            kb_id = existing.get("knowledgeBaseId")
            print(f"    Updating existing KB: {kb_name} (ID: {kb_id})")
            
            result = run_aws_cli(
                ["bedrock-agent", "update-knowledge-base",
                 "--knowledge-base-id", kb_id,
                 "--name", kb_name,
                 "--role-arn", role_arn,
                 "--knowledge-base-configuration", f"file://{kb_cfg_file}",
                 "--storage-configuration", f"file://{storage_cfg_file}"],
                profile=profile, region=region
            )
            kb_arn = result.get("knowledgeBase", {}).get("knowledgeBaseArn")
        else:
            print(f"    Creating new KB: {kb_name}")
            
            # Retry for IAM eventual consistency
            for attempt in range(1, 11):
                try:
                    result = run_aws_cli(
                        ["bedrock-agent", "create-knowledge-base",
                         "--name", kb_name,
                         "--role-arn", role_arn,
                         "--knowledge-base-configuration", f"file://{kb_cfg_file}",
                         "--storage-configuration", f"file://{storage_cfg_file}"],
                        profile=profile, region=region
                    )
                    break
                except subprocess.CalledProcessError as e:
                    if "unable to assume" in str(e.stderr).lower() and attempt < 10:
                        print(f"    Waiting for IAM role... (attempt {attempt}/10)")
                        time.sleep(5 * attempt)
                    else:
                        raise
            
            kb = result.get("knowledgeBase", {})
            kb_id = kb.get("knowledgeBaseId")
            kb_arn = kb.get("knowledgeBaseArn")
        
        if not wait_for_kb_active(profile, region, kb_id):
            raise RuntimeError(f"KB did not become active")
        
        return kb_id, kb_arn
    finally:
        import os
        os.unlink(kb_cfg_file)
        os.unlink(storage_cfg_file)


def find_data_source_by_name(
    profile: Optional[str],
    region: str,
    kb_id: str,
    ds_name: str,
) -> Optional[Dict[str, Any]]:
    """Find a data source by name."""
    try:
        result = run_aws_cli(
            ["bedrock-agent", "list-data-sources", "--knowledge-base-id", kb_id],
            profile=profile, region=region, check=False
        )
        for ds in result.get("dataSourceSummaries", []):
            if ds.get("name") == ds_name:
                ds_id = ds.get("dataSourceId")
                if ds_id:
                    return run_aws_cli(
                        ["bedrock-agent", "get-data-source",
                         "--knowledge-base-id", kb_id,
                         "--data-source-id", ds_id],
                        profile=profile, region=region, check=False
                    ).get("dataSource")
        return None
    except:
        return None


def create_or_update_data_source(
    profile: Optional[str],
    region: str,
    kb_id: str,
    ds_name: str,
    bucket_name: str,
    kms_key_arn: Optional[str] = None,
) -> Optional[str]:
    """Create or update a data source pointing to S3 bucket."""
    bucket_arn = f"arn:aws:s3:::{bucket_name}"
    
    # Data source configuration - type S3, default parsing
    ds_config = {
        "type": "S3",
        "s3Configuration": {
            "bucketArn": bucket_arn
        }
    }
    
    # Write config to temp file
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(ds_config, f)
        ds_cfg_file = f.name
    
    # Encryption config if KMS key provided
    enc_cfg_file = None
    if kms_key_arn:
        enc_config = {"kmsKeyArn": kms_key_arn}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(enc_config, f)
            enc_cfg_file = f.name
    
    try:
        existing = find_data_source_by_name(profile, region, kb_id, ds_name)
        
        if existing:
            ds_id = existing.get("dataSourceId")
            print(f"    Updating existing data source: {ds_name} (ID: {ds_id})")
            
            cmd = ["bedrock-agent", "update-data-source",
                   "--knowledge-base-id", kb_id,
                   "--data-source-id", ds_id,
                   "--name", ds_name,
                   "--data-source-configuration", f"file://{ds_cfg_file}"]
            if enc_cfg_file:
                cmd.extend(["--server-side-encryption-configuration", f"file://{enc_cfg_file}"])
            
            result = run_aws_cli(cmd, profile=profile, region=region)
            return result.get("dataSource", {}).get("dataSourceId")
        else:
            print(f"    Creating new data source: {ds_name}")
            print(f"    Document bucket: {bucket_name}")
            
            cmd = ["bedrock-agent", "create-data-source",
                   "--knowledge-base-id", kb_id,
                   "--name", ds_name,
                   "--data-source-configuration", f"file://{ds_cfg_file}"]
            if enc_cfg_file:
                cmd.extend(["--server-side-encryption-configuration", f"file://{enc_cfg_file}"])
            
            result = run_aws_cli(cmd, profile=profile, region=region)
            ds_id = result.get("dataSource", {}).get("dataSourceId")
            
            if ds_id:
                print(f"    [OK] Created data source: {ds_name} (ID: {ds_id})")
            return ds_id
    finally:
        import os
        os.unlink(ds_cfg_file)
        if enc_cfg_file:
            os.unlink(enc_cfg_file)


def main():
    profile = "ocfo_prod"
    region = "us-east-1"
    
    # KB configurations
    # - s3_bucket_name: General purpose S3 bucket for uploading PDFs (data source)
    # - vector_bucket_name: S3 Vectors bucket for storing embeddings (separate service, same name OK)
    kb_configs = [
        {
            "kb_name": "ocio-sd-kb",
            "instance": "ocio",
            "s3_bucket_name": "ocio-servicedesk-kb-bucket",  # General purpose S3 for documents
            "vector_bucket_name": "ocio-servicedesk-kb-bucket",  # S3 Vectors for embeddings (matches IAM policy)
            "data_source_name": "ocio-sd-kb-datasource",
            "kms_key_arn": "arn:aws:kms:us-east-1:061051261798:key/ba191f77-4b62-42b0-9096-e3e6c8db6a7e",
        },
        {
            "kb_name": "oft-ccu-up-kb",
            "instance": "oft",
            "s3_bucket_name": "oft-ccu-up-kb-bucket",  # General purpose S3 for documents
            "vector_bucket_name": "oft-ccu-up-kb-bucket",  # S3 Vectors for embeddings (matches IAM policy)
            "data_source_name": "oft-ccu-up-kb-datasource",
            "kms_key_arn": "arn:aws:kms:us-east-1:061051261798:key/e5344e83-d4a9-4b68-b971-c6a6fff7e99a",
        },
    ]
    
    print("=" * 60)
    print("Creating Bedrock Knowledge Bases")
    print(f"Profile: {profile}")
    print(f"Region: {region}")
    print("=" * 60)
    
    account_id = get_account_id(profile, region)
    if not account_id:
        print("Error: Could not get AWS account ID", file=sys.stderr)
        sys.exit(1)
    
    print(f"Account ID: {account_id}\n")
    
    script_dir = Path(__file__).parent
    resources_dir = script_dir / "resources"
    
    for cfg in kb_configs:
        kb_name = cfg["kb_name"]
        instance = cfg["instance"]
        s3_bucket = cfg["s3_bucket_name"]
        vector_bucket = cfg["vector_bucket_name"]
        ds_name = cfg["data_source_name"]
        kms_key = cfg["kms_key_arn"]
        
        print(f"\n{'=' * 60}")
        print(f"Processing: {kb_name}")
        print(f"{'=' * 60}")
        
        # Step 1: Create general purpose S3 bucket for documents (PDFs)
        print(f"\n  Step 1: Create General Purpose S3 Bucket for Documents")
        print(f"    Bucket name: {s3_bucket}")
        if not create_general_purpose_s3_bucket(profile, region, s3_bucket, kms_key):
            print(f"  Error: Failed to create document bucket", file=sys.stderr)
            continue
        
        # Step 2: Find or create IAM role
        print(f"\n  Step 2: Setup IAM role")
        role_arn = find_or_create_iam_role(profile, region, instance, account_id, resources_dir)
        if not role_arn:
            print(f"  Error: Could not find or create IAM role", file=sys.stderr)
            continue
        print(f"    Using role: {role_arn}")
        
        # Step 3: Create KB with S3 Vectors storage
        print(f"\n  Step 3: Create Knowledge Base with S3 Vectors")
        try:
            kb_id, kb_arn = create_or_update_kb(
                profile, region, kb_name, role_arn, vector_bucket, account_id
            )
            if not kb_id:
                print(f"  Error: Failed to create KB", file=sys.stderr)
                continue
            print(f"    [OK] KB ID: {kb_id}")
            print(f"    [OK] KB ARN: {kb_arn}")
        except Exception as e:
            print(f"  Error creating KB: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()
            continue
        
        # Step 4: Create data source pointing to the general purpose S3 bucket
        print(f"\n  Step 4: Create Data Source (S3 -> Knowledge Base)")
        print(f"    Connecting KB to S3 bucket: {s3_bucket}")
        try:
            ds_id = create_or_update_data_source(
                profile, region, kb_id, ds_name, s3_bucket, kms_key
            )
            if ds_id:
                print(f"    [OK] Data source ID: {ds_id}")
        except Exception as e:
            print(f"  Error creating data source: {e}", file=sys.stderr)
        
        print(f"\n  [OK] Successfully deployed: {kb_name}")
        print(f"  -----------------------------------------------")
        print(f"    To use the Knowledge Base:")
        print(f"    1. Upload PDFs to: s3://{s3_bucket}/")
        print(f"    2. Sync the data source in AWS Console or run:")
        print(f"       aws bedrock-agent start-ingestion-job --knowledge-base-id {kb_id} --data-source-id {ds_id} --profile {profile} --region {region}")
    
    print(f"\n{'=' * 60}")
    print("Deployment complete!")
    print("=" * 60)
    print("\nSummary of S3 buckets for document upload:")
    for cfg in kb_configs:
        print(f"  - {cfg['kb_name']}: s3://{cfg['s3_bucket_name']}/")


if __name__ == "__main__":
    main()
