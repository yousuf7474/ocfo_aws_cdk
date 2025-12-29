#!/usr/bin/env python3
"""Export Amazon Q in Connect (QIC) configurations in recommended format.

Exports QIC configurations to:
  resources/qic/qic.json

This follows the same pattern as Bedrock KB exports, storing configuration
references (not full IAM policies) for CDK deployment.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from iam_role_exporter import IAMRoleExporter


def safe_filename(name: str) -> str:
    """Replace characters not allowed in Windows file names."""
    return "".join("_" if c in "\\/:*?\"<>|" else c for c in name)


def extract_role_name_from_arn(role_arn: str) -> str:
    """Extract the IAM role name from a role ARN."""
    return role_arn.split("/")[-1]


def get_all_qic_knowledge_bases(qconnect_client, instance_id: str) -> List[Dict[str, Any]]:
    """Return a list of all QIC knowledge bases for a Connect instance."""
    kbs: List[Dict[str, Any]] = []
    
    try:
        # QIC API: list_knowledge_bases requires instanceId as a parameter
        # Handle pagination manually since instanceId must be in each call
        next_token = None
        while True:
            kwargs = {"instanceId": instance_id}
            if next_token:
                kwargs["nextToken"] = next_token
            
            resp = qconnect_client.list_knowledge_bases(**kwargs)
            kbs.extend(resp.get("knowledgeBaseSummaries", []))
            
            next_token = resp.get("nextToken")
            if not next_token:
                break
    except ClientError as e:
        error_msg = str(e)
        # If instanceId is not recognized, the API might have changed or instance might not support QIC
        if "Unknown parameter" in error_msg:
            print(f"  Note: QIC API does not recognize instanceId parameter for {instance_id}", file=sys.stderr)
            print(f"  This instance might not have QIC enabled or API structure differs", file=sys.stderr)
        else:
            print(f"  Failed to list QIC knowledge bases: {e}", file=sys.stderr)
        # Return empty list - don't fail the whole export
        return []
    except Exception as e:
        print(f"  Failed to list QIC knowledge bases for instance {instance_id}: {e}", file=sys.stderr)
        return []
    
    return kbs


def get_qic_knowledge_base_details(qconnect_client, instance_id: str, kb_id: str) -> Optional[Dict[str, Any]]:
    """Get full QIC knowledge base details."""
    try:
        # Try with instanceId first
        try:
            resp = qconnect_client.get_knowledge_base(
                instanceId=instance_id,
                knowledgeBaseId=kb_id
            )
        except ClientError as e:
            # If instanceId is not a valid parameter, try without it
            if "Unknown parameter" in str(e) or "instanceId" in str(e):
                resp = qconnect_client.get_knowledge_base(
                    knowledgeBaseId=kb_id
                )
            else:
                raise
        return resp.get("knowledgeBase")
    except (BotoCoreError, ClientError) as e:
        print(f"  Failed to get QIC knowledge base '{kb_id}': {e}", file=sys.stderr)
        return None


def get_qic_data_integrations(qconnect_client, instance_id: str, kb_id: str) -> List[Dict[str, Any]]:
    """Get data integrations (knowledge sources) for a QIC knowledge base."""
    integrations: List[Dict[str, Any]] = []
    
    try:
        # Try with instanceId first
        try:
            paginator = qconnect_client.get_paginator("list_data_integrations")
            for page in paginator.paginate(
                instanceId=instance_id,
                knowledgeBaseId=kb_id,
                maxResults=100
            ):
                summaries = page.get("dataIntegrationSummaries", [])
                for summary in summaries:
                    integration_id = summary.get("dataIntegrationId")
                    if not integration_id:
                        continue
                    
                    try:
                        resp = qconnect_client.get_data_integration(
                            instanceId=instance_id,
                            knowledgeBaseId=kb_id,
                            dataIntegrationId=integration_id
                        )
                        integrations.append(resp.get("dataIntegration") or {})
                    except (BotoCoreError, ClientError) as e:
                        print(f"    Failed to get data integration '{integration_id}': {e}", file=sys.stderr)
        except ClientError as e:
            # If instanceId is not valid, try without it
            if "Unknown parameter" in str(e) or "instanceId" in str(e):
                paginator = qconnect_client.get_paginator("list_data_integrations")
                for page in paginator.paginate(
                    knowledgeBaseId=kb_id,
                    maxResults=100
                ):
                    summaries = page.get("dataIntegrationSummaries", [])
                    for summary in summaries:
                        integration_id = summary.get("dataIntegrationId")
                        if not integration_id:
                            continue
                        
                        try:
                            resp = qconnect_client.get_data_integration(
                                knowledgeBaseId=kb_id,
                                dataIntegrationId=integration_id
                            )
                            integrations.append(resp.get("dataIntegration") or {})
                        except (BotoCoreError, ClientError) as e2:
                            print(f"    Failed to get data integration '{integration_id}': {e2}", file=sys.stderr)
            else:
                raise
    except Exception as e:
        # Data integrations might not be available for all KBs
        print(f"  Note: Could not list data integrations: {e}")
    
    return integrations


def get_connect_instances(connect_client) -> List[Dict[str, Any]]:
    """Get all Amazon Connect instances."""
    instances: List[Dict[str, Any]] = []
    
    try:
        paginator = connect_client.get_paginator("list_instances")
        for page in paginator.paginate():
            instances.extend(page.get("InstanceSummaryList", []))
    except Exception as e:
        print(f"Failed to list Connect instances: {e}", file=sys.stderr)
        raise
    
    return instances


def get_account_id(profile: str, region: str) -> str:
    """Get AWS account ID."""
    session = boto3.Session(profile_name=profile, region_name=region)
    sts = session.client("sts")
    identity = sts.get_caller_identity()
    return str(identity["Account"])


def create_qic_json(
    qic_dir: Path,
    kb_details: Dict[str, Any],
    instance_arn: str,
    role_logical_name: Optional[str],
    data_integrations: List[Dict[str, Any]],
) -> None:
    """
    Create qic.json with QIC configuration.
    
    This file contains deployment configuration that CDK will use, including:
    - QIC name
    - Connect instance ARN
    - Knowledge source configuration (S3, etc.)
    - Role name (reference, not full policy)
    - KMS key ARN (if applicable)
    """
    kb_name = kb_details.get("name", "")
    
    qic_json = {
        "qicName": kb_name,
        "connectInstanceArn": instance_arn,
    }
    
    # Role name (reference only, CDK will create the role)
    if role_arn:
        qic_json["roleName"] = extract_role_name_from_arn(role_arn)
    
    # Find S3 knowledge source
    s3_integration = None
    for integration in data_integrations:
        source_config = integration.get("sourceConfiguration", {})
        s3_config = source_config.get("s3Configuration")
        if s3_config:
            s3_integration = {
                "integration": integration,
                "s3Config": s3_config,
            }
            break
    
    if s3_integration:
        s3_config = s3_integration["s3Config"]
        bucket_name = s3_config.get("bucketName")
        
        if bucket_name:
            knowledge_source: Dict[str, Any] = {
                "type": "S3",
                "bucketName": bucket_name,
            }
            
            # S3 prefixes
            prefixes = s3_config.get("prefixes", [])
            if prefixes:
                knowledge_source["prefixes"] = prefixes
            
            qic_json["knowledgeSource"] = knowledge_source
    
    # KMS key ARN (if applicable)
    kms_key_arn = kb_details.get("encryptionConfiguration", {}).get("kmsKeyId")
    if kms_key_arn:
        qic_json["kmsKeyArn"] = kms_key_arn
    
    qic_json_path = qic_dir / "qic.json"
    with qic_json_path.open("w", encoding="utf-8") as f:
        json.dump(qic_json, f, indent=2)
    
    print(f"  Created qic.json at: {qic_json_path}")


def export_qic_knowledge_base(
    qconnect_client,
    connect_client,
    kb_summary: Dict[str, Any],
    instance_id: str,
    instance_arn: str,
    export_dir: Path,
    iam_exporter: IAMRoleExporter,
) -> None:
    """Export a single QIC knowledge base to the recommended format."""
    kb_id = kb_summary.get("knowledgeBaseId")
    kb_name = kb_summary.get("name", "unknown-qic")
    
    if not kb_id:
        print(f"Skipping QIC knowledge base without ID: {kb_name}")
        return
    
    print(f"\nExporting QIC Knowledge Base: {kb_name} ({kb_id})")
    
    # Get full KB details
    kb_details = get_qic_knowledge_base_details(qconnect_client, instance_id, kb_id)
    if not kb_details:
        print(f"  Failed to get QIC KB details. Skipping.")
        return
    
    # Create QIC-specific directory
    safe_name = safe_filename(kb_name)
    qic_dir = export_dir / safe_name
    qic_dir.mkdir(parents=True, exist_ok=True)
    
    # Extract role ARN and export role
    role_arn = kb_details.get("roleArn")
    role_logical_name = None
    if role_arn:
        role_logical_name = iam_exporter.export_role(
            role_arn=role_arn,
            component_type="qic",
            resource_mappings={},
        )
    
    # Get data integrations (knowledge sources)
    data_integrations = get_qic_data_integrations(qconnect_client, instance_id, kb_id)
    
    # Create qic.json
    create_qic_json(qic_dir, kb_details, instance_arn, role_logical_name, data_integrations)
    
    if role_logical_name:
        print(f"  IAM role exported with logical name: {role_logical_name}")
    else:
        print("  No roleArn found for this QIC knowledge base.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export Amazon Q in Connect (QIC) configurations in recommended format."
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
        "--instance-id",
        dest="instance_id",
        default=None,
        help="Specific Connect instance ID to export QIC from (if omitted, exports from all instances)",
    )
    parser.add_argument(
        "--kb-id",
        dest="kb_id",
        default=None,
        help="Specific QIC Knowledge Base ID to export (if omitted, exports all)",
    )
    
    args = parser.parse_args()
    profile: str = args.profile
    region: str = args.region
    instance_id_filter: Optional[str] = args.instance_id
    kb_id_filter: Optional[str] = args.kb_id
    
    print(f"Using AWS profile '{profile}' in region '{region}'.")
    
    # Create session and clients
    session = boto3.Session(profile_name=profile, region_name=region)
    qconnect_client = session.client("qconnect", region_name=region)
    connect_client = session.client("connect", region_name=region)
    iam_client = session.client("iam")
    
    # Set up export directory
    script_dir = Path(__file__).resolve().parent
    export_dir = script_dir / "resources" / "qic"
    
    # Set up IAM exporter
    account_id = get_account_id(profile, region)
    resources_dir = script_dir / "resources"
    iam_exporter = IAMRoleExporter(iam_client, resources_dir, account_id)
    
    # Clean existing exports (optional - comment out if you want to keep existing)
    if export_dir.exists():
        shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Export directory: {export_dir}")
    
    # Get Connect instances
    print("Retrieving Amazon Connect instances...")
    try:
        instances = get_connect_instances(connect_client)
    except Exception as e:
        print(f"Error retrieving Connect instances: {e}", file=sys.stderr)
        sys.exit(1)
    
    if not instances:
        print(f"No Amazon Connect instances found in region '{region}' for profile '{profile}'.")
        return
    
    print(f"Found {len(instances)} Connect instance(s).")
    
    # Filter by instance ID if specified
    if instance_id_filter:
        instances = [inst for inst in instances if inst.get("Id") == instance_id_filter]
        if not instances:
            print(f"No Connect instance found with ID '{instance_id_filter}'.")
            return
    
    # Export QIC from each Connect instance
    for instance in instances:
        instance_id = instance.get("Id")
        instance_arn = instance.get("Arn", "")
        
        if not instance_id:
            continue
        
        print(f"\nProcessing Connect instance: {instance_id}")
        
        # Get QIC knowledge bases for this instance
        try:
            kbs = get_all_qic_knowledge_bases(qconnect_client, instance_id)
        except Exception as e:
            print(f"  Failed to list QIC knowledge bases: {e}", file=sys.stderr)
            continue
        
        if not kbs:
            print(f"  No QIC knowledge bases found for instance {instance_id}.")
            continue
        
        print(f"  Found {len(kbs)} QIC knowledge base(s).")
        
        # Filter by KB ID if specified
        if kb_id_filter:
            kbs = [kb for kb in kbs if kb.get("knowledgeBaseId") == kb_id_filter]
            if not kbs:
                print(f"  No QIC knowledge base found with ID '{kb_id_filter}'.")
                continue
        
        # Export each QIC knowledge base
        for kb_summary in kbs:
            try:
                export_qic_knowledge_base(
                    qconnect_client,
                    connect_client,
                    kb_summary,
                    instance_id,
                    instance_arn,
                    export_dir,
                    iam_exporter,
                )
            except Exception as e:
                print(f"  Export failed for QIC KB: {e}", file=sys.stderr)
    
    print()
    print(f"Amazon Q in Connect export complete. Files are located in: {export_dir}")


if __name__ == "__main__":
    main()
