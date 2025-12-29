"""
Bedrock Knowledge Base Stack - DEPRECATED

Bedrock Knowledge Bases are now created externally via CLI.
This file is kept for reference and to print the required SSM variable names.

Required SSM Parameters for Bedrock KB:
======================================
When creating Bedrock Knowledge Bases via CLI, you must create these SSM parameters:

For each Knowledge Base:
  /connect/{project}/{environment}/bedrock/kb/{kb_id}/arn
  
Example:
  /connect/ocio-aws-test/dev/bedrock/kb/VKPRSXJRZ2/arn = arn:aws:bedrock:us-east-1:647132523552:knowledge-base/VKPRSXJRZ2

Known Knowledge Base ARNs from arn_ssm_mappings.json:
  - arn:aws:bedrock:us-east-1:647132523552:knowledge-base/WQCLNNTAS2 -> /connect/otr-aws-test/bedrock/knowledge-bases/WQCLNNTAS2/arn
  - arn:aws:bedrock:us-east-1:647132523552:knowledge-base/VKPRSXJRZ2 -> /connect/otr-aws-test/bedrock/knowledge-bases/VKPRSXJRZ2/arn

These ARNs are referenced in Lex bot intents (qnAIntentConfiguration.dataSourceConfiguration.bedrockKnowledgeStoreConfiguration).
"""
from __future__ import annotations

import os
from typing import Any, Dict, Sequence

import aws_cdk as cdk
from aws_cdk import Stack

try:
    from ..utils.resource_discovery import discover_bedrock_kb_arns, load_arn_ssm_mappings
except ImportError:
    from utils.resource_discovery import discover_bedrock_kb_arns, load_arn_ssm_mappings  # type: ignore


def print_required_bedrock_ssm_params(project: str, environment_name: str) -> Dict[str, str]:
    """
    Print the required SSM parameter names for Bedrock Knowledge Bases.
    Returns a dict mapping KB ARN -> suggested SSM param name.
    
    Call this function to see what SSM parameters need to be created
    after deploying Bedrock KBs via CLI.
    """
    kb_arns = discover_bedrock_kb_arns()
    arn_mappings = load_arn_ssm_mappings()
    
    result = {}
    
    print("\n" + "=" * 80)
    print("BEDROCK KNOWLEDGE BASE SSM PARAMETERS REQUIRED")
    print("=" * 80)
    print(f"\nProject: {project}")
    print(f"Environment: {environment_name}")
    print("\nAfter creating Bedrock KBs via CLI, create these SSM parameters:")
    print("-" * 80)
    
    for kb_arn, existing_ssm in kb_arns.items():
        # Extract KB ID
        kb_id = kb_arn.split("/")[-1] if "/" in kb_arn else "default"
        
        # Check if there's already an SSM mapping
        if kb_arn in arn_mappings:
            ssm_path = arn_mappings[kb_arn]
            print(f"\n  Existing mapping:")
            print(f"    ARN: {kb_arn}")
            print(f"    SSM: {ssm_path}")
        else:
            ssm_path = f"/connect/{project}/{environment_name}/bedrock/kb/{kb_id}/arn"
            print(f"\n  New parameter needed:")
            print(f"    ARN: {kb_arn}")
            print(f"    SSM: {ssm_path}")
        
        result[kb_arn] = ssm_path
        
        # Print AWS CLI command to create the parameter
        print(f"\n  AWS CLI command:")
        print(f"    aws ssm put-parameter --name \"{ssm_path}\" --value \"{kb_arn}\" --type String --overwrite")
    
    print("\n" + "=" * 80)
    print("PowerShell commands to create all parameters:")
    print("-" * 80)
    for kb_arn, ssm_path in result.items():
        print(f'aws ssm put-parameter --name "{ssm_path}" --value "{kb_arn}" --type String --overwrite')
    print("=" * 80 + "\n")
    
    return result


class BedrockKnowledgeBaseStack(Stack):
    """
    DEPRECATED: Bedrock Knowledge Bases are now created externally via CLI.
    
    This stack is a no-op but kept for backwards compatibility.
    It will print the required SSM parameters that need to be created manually.
    """

    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        use_kms: bool = False,
        s3_kms_key_arn: str = "",
        default_kms_key_arn: str = "",
        knowledge_base_specs: Sequence[Any] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Just print the required SSM params - don't create any resources
        self.knowledge_base_arns_by_slug: Dict[str, str] = {}
        
        print("\n[BedrockKnowledgeBaseStack] DEPRECATED - Bedrock KBs are created via CLI")
        self._required_params = print_required_bedrock_ssm_params(project, environment_name)
        
        # Store the ARN->SSM mappings for reference
        for kb_arn, ssm_path in self._required_params.items():
            kb_id = kb_arn.split("/")[-1] if "/" in kb_arn else "default"
            self.knowledge_base_arns_by_slug[kb_id] = kb_arn


# Convenience function to run standalone
if __name__ == "__main__":
    import sys
    project = sys.argv[1] if len(sys.argv) > 1 else "ocio-aws-test"
    environment = sys.argv[2] if len(sys.argv) > 2 else "dev"
    print_required_bedrock_ssm_params(project, environment)
