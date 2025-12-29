#!/usr/bin/env python3
"""Export AWS Bedrock Knowledge Base configurations in recommended format.

Exports KB configurations to:
  resources/bedrock_kb/kb.json
  resources/bedrock_kb/datasource_s3.json

This follows the same pattern as Lex and Lambda exports, storing configuration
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


def get_all_knowledge_bases(bedrock_agent, region: str) -> List[Dict[str, Any]]:
    """Return a list of all Bedrock Knowledge Bases in the given region."""
    kbs: List[Dict[str, Any]] = []
    
    try:
        paginator = bedrock_agent.get_paginator("list_knowledge_bases")
        for page in paginator.paginate(maxResults=100):
            kbs.extend(page.get("knowledgeBaseSummaries", []))
    except Exception as e:
        print(f"Failed to list knowledge bases: {e}", file=sys.stderr)
        raise
    
    return kbs


def get_knowledge_base_details(bedrock_agent, kb_id: str) -> Optional[Dict[str, Any]]:
    """Get full knowledge base details."""
    try:
        resp = bedrock_agent.get_knowledge_base(knowledgeBaseId=kb_id)
        return resp.get("knowledgeBase")
    except (BotoCoreError, ClientError) as e:
        print(f"  Failed to get knowledge base '{kb_id}': {e}", file=sys.stderr)
        return None


def get_data_sources(bedrock_agent, kb_id: str) -> List[Dict[str, Any]]:
    """Get all data sources for a knowledge base."""
    data_sources: List[Dict[str, Any]] = []
    
    try:
        paginator = bedrock_agent.get_paginator("list_data_sources")
        for page in paginator.paginate(knowledgeBaseId=kb_id, maxResults=100):
            summaries = page.get("dataSourceSummaries", [])
            for summary in summaries:
                ds_id = summary.get("dataSourceId")
                if not ds_id:
                    continue
                
                try:
                    ds_resp = bedrock_agent.get_data_source(
                        knowledgeBaseId=kb_id,
                        dataSourceId=ds_id
                    )
                    data_sources.append(ds_resp.get("dataSource") or {})
                except (BotoCoreError, ClientError) as e:
                    print(f"    Failed to get data source '{ds_id}': {e}", file=sys.stderr)
    except Exception as e:
        print(f"  Failed to list data sources: {e}", file=sys.stderr)
    
    return data_sources


def get_account_id(profile: str, region: str) -> str:
    """Get AWS account ID."""
    session = boto3.Session(profile_name=profile, region_name=region)
    sts = session.client("sts")
    identity = sts.get_caller_identity()
    return str(identity["Account"])


def create_kb_json(
    kb_dir: Path,
    kb_details: Dict[str, Any],
    role_logical_name: Optional[str],
) -> None:
    """
    Create kb.json with Knowledge Base configuration.
    
    This file contains deployment configuration that CDK will use, including:
    - KB name
    - Embedding model ARN
    - Vector store configuration (OpenSearch Serverless, Aurora, etc.)
    - Role name (reference, not full policy)
    - KMS key ARN (if applicable)
    """
    kb_name = kb_details.get("name", "")
    kb_config = kb_details.get("knowledgeBaseConfiguration", {})
    storage_config = kb_details.get("storageConfiguration", {})
    
    kb_json = {
        "knowledgeBaseName": kb_name,
    }
    
    # Role logical name (reference only, CDK will create the role)
    if role_logical_name:
        kb_json["roleLogicalName"] = role_logical_name
    
    # Embedding model ARN
    embedding_model_arn = kb_config.get("vectorKnowledgeBaseConfiguration", {}).get("embeddingModelArn")
    if embedding_model_arn:
        kb_json["embeddingModelArn"] = embedding_model_arn
    
    # Vector store configuration
    vector_config = storage_config.get("vectorKnowledgeBaseConfiguration", {})
    if vector_config:
        vector_store: Dict[str, Any] = {}
        
        # Determine vector store type
        opensearch_config = vector_config.get("opensearchServerlessConfiguration")
        rds_config = vector_config.get("rdsConfiguration")
        pinecone_config = vector_config.get("pineconeConfiguration")
        
        if opensearch_config:
            vector_store["type"] = "OPENSEARCH_SERVERLESS"
            collection_arn = opensearch_config.get("collectionArn")
            if collection_arn:
                vector_store["collectionArn"] = collection_arn
            
            index_name = opensearch_config.get("vectorIndexName")
            if index_name:
                vector_store["vectorIndexName"] = index_name
            
            field_mapping = opensearch_config.get("fieldMapping", {})
            if field_mapping:
                vector_store["fieldMapping"] = {
                    "vectorField": field_mapping.get("vectorField", "vector"),
                    "textField": field_mapping.get("textField", "text"),
                    "metadataField": field_mapping.get("metadataField", "metadata"),
                }
        
        elif rds_config:
            vector_store["type"] = "RDS"
            # Add RDS-specific fields as needed
            resource_arn = rds_config.get("resourceArn")
            if resource_arn:
                vector_store["resourceArn"] = resource_arn
            credentials_secret_arn = rds_config.get("credentialsSecretArn")
            if credentials_secret_arn:
                vector_store["credentialsSecretArn"] = credentials_secret_arn
            database_name = rds_config.get("databaseName")
            if database_name:
                vector_store["databaseName"] = database_name
            table_name = rds_config.get("tableName")
            if table_name:
                vector_store["tableName"] = table_name
        
        elif pinecone_config:
            vector_store["type"] = "PINECONE"
            # Add Pinecone-specific fields as needed
            connection_string = pinecone_config.get("connectionString")
            if connection_string:
                vector_store["connectionString"] = connection_string
            credentials_secret_arn = pinecone_config.get("credentialsSecretArn")
            if credentials_secret_arn:
                vector_store["credentialsSecretArn"] = credentials_secret_arn
            namespace = pinecone_config.get("namespace")
            if namespace:
                vector_store["namespace"] = namespace
        
        if vector_store:
            kb_json["vectorStore"] = vector_store
    
    # KMS key ARN (if applicable)
    kms_key_arn = storage_config.get("opensearchServerlessConfiguration", {}).get("kmsKeyArn")
    if not kms_key_arn:
        kms_key_arn = storage_config.get("rdsConfiguration", {}).get("kmsKeyArn")
    if not kms_key_arn:
        kms_key_arn = storage_config.get("pineconeConfiguration", {}).get("kmsKeyArn")
    
    if kms_key_arn:
        kb_json["kmsKeyArn"] = kms_key_arn
    
    kb_json_path = kb_dir / "kb.json"
    with kb_json_path.open("w", encoding="utf-8") as f:
        json.dump(kb_json, f, indent=2)
    
    print(f"  Created kb.json at: {kb_json_path}")


def create_datasource_s3_json(
    kb_dir: Path,
    data_sources: List[Dict[str, Any]],
) -> None:
    """
    Create datasource_s3.json with S3 data source configuration.
    
    This file contains S3 data source configuration including:
    - Data source name
    - S3 bucket name and prefixes
    - Chunking strategy
    """
    # Find S3 data sources
    s3_data_sources = []
    for ds in data_sources:
        ds_config = ds.get("dataSourceConfiguration", {})
        s3_config = ds_config.get("s3Configuration")
        if s3_config:
            s3_data_sources.append({
                "dataSource": ds,
                "s3Config": s3_config,
            })
    
    if not s3_data_sources:
        print("  No S3 data sources found; skipping datasource_s3.json")
        return
    
    # For now, use the first S3 data source (can be extended to support multiple)
    # In practice, most KBs have one S3 data source
    ds = s3_data_sources[0]["dataSource"]
    s3_config = s3_data_sources[0]["s3Config"]
    
    bucket_arn = s3_config.get("bucketArn", "")
    # Extract bucket name from ARN: arn:aws:s3:::bucket-name
    bucket_name = bucket_arn.split(":::")[-1] if ":::" in bucket_arn else ""
    
    if not bucket_name:
        print("  Could not extract bucket name from ARN; skipping datasource_s3.json")
        return
    
    ds_name = ds.get("name", "")
    
    datasource_json = {
        "dataSourceName": ds_name,
        "bucketName": bucket_name,
    }
    
    # S3 prefixes/inclusions
    inclusion_prefixes = s3_config.get("inclusionPrefixes", [])
    if inclusion_prefixes:
        datasource_json["prefixes"] = inclusion_prefixes
    
    # Chunking configuration
    chunking_config = ds_config.get("chunkingConfiguration", {})
    if chunking_config:
        chunking_strategy = chunking_config.get("chunkingStrategy", "")
        if chunking_strategy == "FIXED_SIZE":
            fixed_size_config = chunking_config.get("fixedSizeChunkingConfiguration", {})
            if fixed_size_config:
                chunking: Dict[str, Any] = {
                    "strategy": "FIXED_SIZE",
                }
                max_tokens = fixed_size_config.get("maxTokens")
                if max_tokens:
                    chunking["maxTokens"] = max_tokens
                overlap_percentage = fixed_size_config.get("overlapPercentage")
                if overlap_percentage is not None:
                    chunking["overlapPercentage"] = overlap_percentage
                
                datasource_json["chunking"] = chunking
    
    datasource_json_path = kb_dir / "datasource_s3.json"
    with datasource_json_path.open("w", encoding="utf-8") as f:
        json.dump(datasource_json, f, indent=2)
    
    print(f"  Created datasource_s3.json at: {datasource_json_path}")


def export_knowledge_base(
    bedrock_agent,
    kb_summary: Dict[str, Any],
    export_dir: Path,
    iam_exporter: IAMRoleExporter,
) -> None:
    """Export a single knowledge base to the recommended format."""
    kb_id = kb_summary.get("knowledgeBaseId")
    kb_name = kb_summary.get("name", "unknown-kb")
    
    if not kb_id:
        print(f"Skipping knowledge base without ID: {kb_name}")
        return
    
    print(f"\nExporting Knowledge Base: {kb_name} ({kb_id})")
    
    # Get full KB details
    kb_details = get_knowledge_base_details(bedrock_agent, kb_id)
    if not kb_details:
        print(f"  Failed to get KB details. Skipping.")
        return
    
    # Create KB-specific directory
    safe_name = safe_filename(kb_name)
    kb_dir = export_dir / safe_name
    kb_dir.mkdir(parents=True, exist_ok=True)
    
    # Extract role ARN and export role
    role_arn = kb_details.get("roleArn")
    role_logical_name = None
    if role_arn:
        role_logical_name = iam_exporter.export_role(
            role_arn=role_arn,
            component_type="bedrock_kb",
            resource_mappings={},
        )
    
    # Create kb.json
    create_kb_json(kb_dir, kb_details, role_logical_name)
    
    # Get data sources
    data_sources = get_data_sources(bedrock_agent, kb_id)
    
    # Create datasource_s3.json if S3 data sources exist
    if data_sources:
        create_datasource_s3_json(kb_dir, data_sources)
    
    if role_logical_name:
        print(f"  IAM role exported with logical name: {role_logical_name}")
    else:
        print("  No roleArn found for this knowledge base.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export AWS Bedrock Knowledge Base configurations in recommended format."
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
        "--kb-id",
        dest="kb_id",
        default=None,
        help="Specific Knowledge Base ID to export (if omitted, exports all)",
    )
    
    args = parser.parse_args()
    profile: str = args.profile
    region: str = args.region
    kb_id_filter: Optional[str] = args.kb_id
    
    print(f"Using AWS profile '{profile}' in region '{region}'.")
    
    # Create session and client
    session = boto3.Session(profile_name=profile, region_name=region)
    bedrock_agent = session.client("bedrock-agent", region_name=region)
    iam_client = session.client("iam")
    
    # Set up export directory
    script_dir = Path(__file__).resolve().parent
    export_dir = script_dir / "resources" / "bedrock_kb"
    resources_dir = script_dir / "resources"
    
    # Get account ID and set up IAM exporter
    account_id = get_account_id(profile, region)
    iam_exporter = IAMRoleExporter(iam_client, resources_dir, account_id)
    
    # Clean existing exports (optional - comment out if you want to keep existing)
    if export_dir.exists():
        shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Export directory: {export_dir}")
    
    # Get all knowledge bases
    print("Retrieving Bedrock Knowledge Bases...")
    try:
        kbs = get_all_knowledge_bases(bedrock_agent, region)
    except Exception as e:
        print(f"Error retrieving knowledge bases: {e}", file=sys.stderr)
        sys.exit(1)
    
    if not kbs:
        print(f"No Bedrock Knowledge Bases found in region '{region}' for profile '{profile}'.")
        return
    
    print(f"Found {len(kbs)} knowledge base(s).")
    
    # Filter by KB ID if specified
    if kb_id_filter:
        kbs = [kb for kb in kbs if kb.get("knowledgeBaseId") == kb_id_filter]
        if not kbs:
            print(f"No knowledge base found with ID '{kb_id_filter}'.")
            return
    
    # Export each knowledge base
    for kb_summary in kbs:
        try:
            export_knowledge_base(
                bedrock_agent=bedrock_agent,
                kb_summary=kb_summary,
                export_dir=export_dir,
                iam_exporter=iam_exporter,
            )
        except Exception as e:
            print(f"  Export failed for KB: {e}", file=sys.stderr)
    
    print()
    print(f"Bedrock Knowledge Base export complete. Files are located in: {export_dir}")


if __name__ == "__main__":
    main()
