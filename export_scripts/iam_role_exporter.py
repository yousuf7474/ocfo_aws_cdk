#!/usr/bin/env python3
"""Centralized IAM role export module.

Exports IAM roles in portable format with Ref objects for CDK deployment.
Creates:
  resources/iam/roles/<roleLogicalName>.role.json
  resources/iam/roles/<roleLogicalName>.policies.json
"""

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError


class IAMRoleExporter:
    """Exports IAM roles in portable format for CDK deployment."""
    
    def __init__(self, iam_client, export_dir: Path, account_id: str):
        self.iam_client = iam_client
        self.export_dir = export_dir
        self.account_id = account_id
        self.exported_roles: Set[str] = set()
        self.role_logical_names: Dict[str, str] = {}  # role_name -> logical_name
        
        # Ensure export directory exists
        self.roles_dir = export_dir / "iam" / "roles"
        self.roles_dir.mkdir(parents=True, exist_ok=True)
    
    def generate_logical_name(self, role_name: str, component_type: str) -> str:
        """Generate a portable logical name from role name and component type."""
        # Normalize: lowercase, replace hyphens with underscores
        normalized = role_name.lower().replace("-", "_")
        # Prefix with component type
        logical_name = f"{component_type}_{normalized}"
        return logical_name
    
    def extract_role_name_from_arn(self, role_arn: str) -> str:
        """Extract the IAM role name from a role ARN."""
        return role_arn.split("/")[-1]
    
    def parse_arn(self, arn: str) -> Optional[Dict[str, str]]:
        """Parse an ARN into components."""
        # arn:aws:service:region:account:resource
        parts = arn.split(":", 5)
        if len(parts) < 6:
            return None
        return {
            "partition": parts[1],
            "service": parts[2],
            "region": parts[3],
            "account": parts[4],
            "resource": parts[5],
        }
    
    def convert_arn_to_ref(self, arn: str, resource_mappings: Dict[str, str]) -> Optional[Dict[str, Any]]:
        """
        Convert an ARN to a Ref object if it's a resource we'll create in CDK.
        Returns None if it's an external dependency or can't be converted.
        """
        parsed = self.parse_arn(arn)
        if not parsed:
            return None
        
        # Skip if it's from a different account (external dependency)
        if parsed["account"] != self.account_id:
            return None
        
        service = parsed["service"]
        resource = parsed["resource"]
        
        # DynamoDB table
        if service == "dynamodb":
            # Format: table/TableName or table/TableName/index/IndexName
            if resource.startswith("table/"):
                table_name = resource.split("/")[1]
                if "/index/" in resource:
                    index_name = resource.split("/index/")[1]
                    return {
                        "Ref": "DynamoTableArn",
                        "name": table_name,
                        "attr": "ArnWithIndex",
                        "index": index_name,
                    }
                else:
                    return {
                        "Ref": "DynamoTableArn",
                        "name": table_name,
                    }
        
        # Lambda function
        elif service == "lambda":
            # Format: function:FunctionName
            if resource.startswith("function:"):
                function_name = resource.split(":", 1)[1]
                return {
                    "Ref": "LambdaArn",
                    "name": function_name,
                }
        
        # S3 bucket
        elif service == "s3":
            # Format: bucket-name or bucket-name/prefix/*
            if "/" in resource:
                bucket_name, prefix_pattern = resource.split("/", 1)
                # Remove trailing /* if present
                prefix = prefix_pattern.rstrip("/*")
                return {
                    "Ref": "S3ObjectArnPrefix",
                    "name": bucket_name,
                    "prefix": prefix,
                }
            else:
                return {
                    "Ref": "S3BucketArn",
                    "name": resource,
                }
        
        # KMS key (usually imported, but check if it's in mappings)
        elif service == "kms":
            # Format: key/key-id
            if resource.startswith("key/"):
                key_id = resource.split("/", 1)[1]
                # Check if this is a known imported key
                if key_id in resource_mappings.get("kms_keys", {}):
                    return {
                        "Ref": "KmsKeyArn",
                        "name": resource_mappings["kms_keys"][key_id],
                    }
                # Otherwise, treat as external dependency
                return {
                    "Ref": "KmsKeyArn",
                    "name": f"ImportedKey_{key_id[:8]}",
                }
        
        # SSM Parameter
        elif service == "ssm":
            # Format: parameter/param-name
            if resource.startswith("parameter/"):
                param_name = resource.split("/", 1)[1]
                return {
                    "Ref": "SsmParamArn",
                    "name": param_name,
                }
        
        # Secrets Manager
        elif service == "secretsmanager":
            # Format: secret:secret-name-6RandomChars
            if resource.startswith("secret:"):
                secret_name = resource.split(":", 1)[1]
                # Remove random suffix if present (format: name-6chars)
                if re.match(r".+-[A-Za-z0-9]{6}$", secret_name):
                    secret_name = secret_name[:-7]
                return {
                    "Ref": "SecretArn",
                    "name": secret_name,
                }
        
        # Connect instance (usually imported)
        elif service == "connect":
            # Format: instance/instance-id
            if resource.startswith("instance/"):
                instance_id = resource.split("/", 1)[1]
                return {
                    "Ref": "ConnectInstanceArn",
                    "name": "PrimaryConnectInstance",
                }
        
        # CloudWatch Logs
        elif service == "logs":
            # Format: log-group:log-group-name or log-group:/aws/lambda/function-name
            if resource.startswith("log-group:"):
                log_group_name = resource.split(":", 1)[1]
                # Extract function name if it's a Lambda log group
                if log_group_name.startswith("/aws/lambda/"):
                    function_name = log_group_name.replace("/aws/lambda/", "")
                    return {
                        "Ref": "CloudWatchLogGroupArn",
                        "name": function_name,
                    }
                else:
                    # Generic log group - use as-is but mark as external
                    return {
                        "Ref": "CloudWatchLogGroupArn",
                        "name": log_group_name.replace("/", "_"),
                    }
        
        # Bedrock Knowledge Base
        elif service == "bedrock":
            # Format: knowledge-base/kb-id
            if resource.startswith("knowledge-base/"):
                kb_id = resource.split("/", 1)[1]
                return {
                    "Ref": "BedrockKnowledgeBaseArn",
                    "name": f"KB_{kb_id}",
                }
        
        return None
    
    def normalize_statement(self, statement: Dict[str, Any], resource_mappings: Dict[str, str]) -> Dict[str, Any]:
        """Normalize a policy statement, converting ARNs to Ref objects."""
        normalized = {
            "effect": statement.get("Effect", "Allow"),
        }
        
        if "Sid" in statement:
            normalized["sid"] = statement["Sid"]
        
        # Actions
        actions = statement.get("Action", [])
        if isinstance(actions, str):
            actions = [actions]
        normalized["actions"] = sorted(actions)
        
        # Resources - convert ARNs to Ref objects
        resources = statement.get("Resource", [])
        if isinstance(resources, str):
            resources = [resources]
        
        normalized_resources = []
        for resource_arn in resources:
            # First try the standard conversion
            ref_obj = self.convert_arn_to_ref(resource_arn, resource_mappings)
            if ref_obj:
                normalized_resources.append(ref_obj)
                continue
            
            # Check if this is a CloudWatch Logs ARN (common Lambda execution policy pattern)
            # Format: arn:aws:logs:region:account:* (wildcard for all log groups)
            # Format: arn:aws:logs:region:account:log-group:/aws/lambda/function-name:*
            if ":logs:" in resource_arn:
                # Handle wildcard logs ARN (common in Lambda execution policies)
                # Pattern: arn:aws:logs:region:account:*
                if resource_arn.endswith(":*") and f":{self.account_id}:" in resource_arn:
                    # Replace account ID with placeholder (000000000000) for portability
                    # CDK deployment will replace this with actual account ID
                    normalized_arn = resource_arn.replace(f":{self.account_id}:", ":000000000000:")
                    normalized_resources.append(normalized_arn)
                    continue
                
                # Handle specific log group ARN
                if ":log-group:" in resource_arn:
                    # Extract log group name
                    log_group_part = resource_arn.split(":log-group:")[1].split(":")[0]
                    if log_group_part.startswith("/aws/lambda/"):
                        function_name = log_group_part.replace("/aws/lambda/", "")
                        normalized_resources.append({
                            "Ref": "CloudWatchLogGroupArn",
                            "name": function_name,
                        })
                        continue
                    else:
                        # Generic log group - extract name
                        log_group_name = log_group_part.lstrip("/")
                        normalized_resources.append({
                            "Ref": "CloudWatchLogGroupArn",
                            "name": log_group_name.replace("/", "_"),
                        })
                        continue
            
            # Check if this is a Bedrock KB ARN
            # Format: arn:aws:bedrock:region:account:knowledge-base/kb-id
            if ":bedrock:" in resource_arn and ":knowledge-base/" in resource_arn:
                kb_part = resource_arn.split(":knowledge-base/")[1]
                kb_id = kb_part.split(":")[0] if ":" in kb_part else kb_part
                normalized_resources.append({
                    "Ref": "BedrockKnowledgeBaseArn",
                    "name": f"KB_{kb_id}",
                })
                continue
            
            # For any ARN containing the source account ID, replace account ID with placeholder
            if f":{self.account_id}:" in resource_arn:
                # Replace account ID with placeholder (000000000000) for portability
                # Pattern: arn:aws:service:region:ACCOUNT_ID:resource
                # Replace with: arn:aws:service:region:000000000000:resource
                # CDK deployment will replace 000000000000 with actual account ID
                normalized_arn = resource_arn.replace(f":{self.account_id}:", ":000000000000:")
                normalized_resources.append(normalized_arn)
                continue
            else:
                # No account ID - keep as-is (might be external/cross-account)
                normalized_resources.append(resource_arn)
        
        normalized["resources"] = normalized_resources
        
        # Conditions (if present)
        if "Condition" in statement:
            normalized["conditions"] = statement["Condition"]
        
        return normalized
    
    def export_role_trust(self, role_name: str, role_details: Dict[str, Any], component_type: str) -> Dict[str, Any]:
        """Export role trust policy in portable format."""
        logical_name = self.generate_logical_name(role_name, component_type)
        
        assume_role_doc = role_details.get("AssumeRolePolicyDocument", {})
        if isinstance(assume_role_doc, str):
            assume_role_doc = json.loads(assume_role_doc)
        
        trust_policy = {
            "logicalName": logical_name,
            "roleName": role_name,
        }
        
        if "Description" in role_details:
            trust_policy["description"] = role_details["Description"]
        
        # Extract service principals from trust policy
        statements = assume_role_doc.get("Statement", [])
        if isinstance(statements, dict):
            statements = [statements]
        
        service_principals = []
        conditions = {}
        
        for stmt in statements:
            if stmt.get("Effect") != "Allow":
                continue
            
            principal = stmt.get("Principal", {})
            if isinstance(principal, str):
                # Handle string principal (e.g., "*")
                if principal == "*":
                    continue  # Skip wildcard
                principal = {"AWS": principal}
            
            # Extract service principals
            if "Service" in principal:
                services = principal["Service"]
                if isinstance(services, str):
                    services = [services]
                for svc in services:
                    # Only include service principals, not ARNs
                    if svc.endswith(".amazonaws.com"):
                        service_principals.append(svc)
            
            # Extract conditions (make them portable)
            if "Condition" in stmt:
                # Only include portable conditions (no account IDs)
                cond = stmt["Condition"]
                portable_cond = {}
                for key, value in cond.items():
                    # Skip conditions with account IDs
                    if isinstance(value, dict):
                        for k, v in value.items():
                            if isinstance(v, str) and f":{self.account_id}:" in v:
                                continue  # Skip account-specific conditions
                            portable_cond[key] = {k: v}
                    elif isinstance(value, str) and f":{self.account_id}:" not in value:
                        portable_cond[key] = value
                
                if portable_cond:
                    conditions.update(portable_cond)
        
        trust_policy["assumeRole"] = {
            "servicePrincipals": sorted(set(service_principals)),
            "conditions": conditions if conditions else {},
        }
        
        # Managed policies
        managed_policies = []
        attached_policies = role_details.get("AttachedPolicies", [])
        for ap in attached_policies:
            policy_arn = ap.get("PolicyArn", "")
            # Extract policy name (e.g., arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole)
            if "/" in policy_arn:
                policy_name = policy_arn.split("/")[-1]
                # For AWS managed policies, use short name
                if policy_arn.startswith("arn:aws:iam::aws:policy/"):
                    managed_policies.append(policy_name)
                else:
                    # For customer managed policies, keep full ARN but note it's external
                    managed_policies.append(policy_arn)
        
        if managed_policies:
            trust_policy["managedPolicies"] = managed_policies
        
        # Tags
        tags = role_details.get("Tags", [])
        if tags:
            tag_dict = {tag["Key"]: tag["Value"] for tag in tags}
            trust_policy["tags"] = tag_dict
        
        return trust_policy
    
    def export_role_policies(self, role_name: str, role_details: Dict[str, Any], component_type: str, resource_mappings: Dict[str, str]) -> Dict[str, Any]:
        """Export inline policies in portable format."""
        logical_name = self.generate_logical_name(role_name, component_type)
        
        policies_doc = {
            "logicalName": logical_name,
            "roleName": role_name,
            "inlinePolicies": [],
        }
        
        # Get inline policies
        inline_policy_names = role_details.get("PolicyNames", [])
        for policy_name in inline_policy_names:
            try:
                resp = self.iam_client.get_role_policy(
                    RoleName=role_name,
                    PolicyName=policy_name
                )
                policy_doc = resp.get("PolicyDocument", {})
                if isinstance(policy_doc, str):
                    policy_doc = json.loads(policy_doc)
                
                statements = policy_doc.get("Statement", [])
                if isinstance(statements, dict):
                    statements = [statements]
                
                normalized_statements = [
                    self.normalize_statement(stmt, resource_mappings)
                    for stmt in statements
                ]
                
                policies_doc["inlinePolicies"].append({
                    "policyName": policy_name,
                    "statements": normalized_statements,
                })
            except (BotoCoreError, ClientError) as e:
                print(f"  Failed to get inline policy '{policy_name}': {e}", file=sys.stderr)
        
        return policies_doc
    
    def export_role(
        self,
        role_arn: str,
        component_type: str,
        resource_mappings: Optional[Dict[str, str]] = None,
    ) -> Optional[str]:
        """
        Export a role to the IAM roles directory.
        Returns the logical name if successful, None otherwise.
        """
        if resource_mappings is None:
            resource_mappings = {}
        
        role_name = self.extract_role_name_from_arn(role_arn)
        logical_name = self.generate_logical_name(role_name, component_type)
        
        # Check if already exported
        if logical_name in self.exported_roles:
            return logical_name
        
        print(f"  Exporting IAM role: {role_name} (logical: {logical_name})")
        
        try:
            # Get role details
            role_resp = self.iam_client.get_role(RoleName=role_name)
            role_details = role_resp.get("Role", {})
            
            # Get attached policies
            attached_resp = self.iam_client.list_attached_role_policies(RoleName=role_name)
            role_details["AttachedPolicies"] = attached_resp.get("AttachedPolicies", [])
            
            # Get inline policy names
            inline_resp = self.iam_client.list_role_policies(RoleName=role_name)
            role_details["PolicyNames"] = inline_resp.get("PolicyNames", [])
            
            # Get tags
            tags_resp = self.iam_client.list_role_tags(RoleName=role_name)
            role_details["Tags"] = tags_resp.get("Tags", [])
            
        except (BotoCoreError, ClientError) as e:
            print(f"  Failed to get role '{role_name}': {e}", file=sys.stderr)
            return None
        
        # Export trust policy
        trust_policy = self.export_role_trust(role_name, role_details, component_type)
        role_json_path = self.roles_dir / f"{logical_name}.role.json"
        with role_json_path.open("w", encoding="utf-8") as f:
            json.dump(trust_policy, f, indent=2)
        
        # Export inline policies
        policies_doc = self.export_role_policies(role_name, role_details, component_type, resource_mappings)
        policies_json_path = self.roles_dir / f"{logical_name}.policies.json"
        with policies_json_path.open("w", encoding="utf-8") as f:
            json.dump(policies_doc, f, indent=2)
        
        self.exported_roles.add(logical_name)
        self.role_logical_names[role_name] = logical_name
        
        print(f"    Exported to: {role_json_path.name} and {policies_json_path.name}")
        
        return logical_name
    
    def get_logical_name(self, role_name: str) -> Optional[str]:
        """Get the logical name for a role if it's been exported."""
        return self.role_logical_names.get(role_name)
