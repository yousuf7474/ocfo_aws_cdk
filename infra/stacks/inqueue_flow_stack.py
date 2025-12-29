"""
InQueue Flow Stack for Amazon Connect.

Creates the in-queue flow that plays while callers wait.
Discovers existing inqueue flows from resources/connect/instances/{instance}/flows/.

Uses CloudFormation Fn::Sub for deploy-time ARN resolution via SSM parameters.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Tuple

import aws_cdk as cdk
from aws_cdk import Stack, Fn, aws_connect as connect, aws_ssm as ssm

try:
    from ..utils.resource_discovery import (
        get_instance_folder_for_environment,
        convert_arn_ssm_mappings_to_target,
        RESOURCES_DIR,
    )
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        get_instance_folder_for_environment,
        convert_arn_ssm_mappings_to_target,
        RESOURCES_DIR,
    )


class InQueueFlowStack(Stack):
    """
    Creates the in-queue flow for callers waiting in queue.
    
    Discovers inqueue flows from resources/connect/instances/{instance}/flows/
    or creates a minimal default flow.
    """
    
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn: str,
        instance_folder: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._project = project
        self._environment_name = environment_name
        # Load and convert ARN mappings for replacing hardcoded ARNs
        self._arn_ssm_mappings = convert_arn_ssm_mappings_to_target(project, environment_name)
        print(f"[InQueueFlowStack] Loaded {len(self._arn_ssm_mappings)} ARN mappings")

        instance_arn = connect_instance_arn

        # Determine instance folder
        if not instance_folder:
            domain = project.split("-")[0] if "-" in project else project
            instance_folder = get_instance_folder_for_environment(domain, environment_name)

        # Try to load inqueue flow from resources
        discovered_content = self._load_inqueue_flow(instance_folder)
        
        if discovered_content:
            # Use discovered flow content - collect ARN -> placeholder mappings
            content_json, ssm_replacements = self._process_content(discovered_content)
            
            if ssm_replacements:
                # Build substitution map for Fn.sub - resolve SSM params at deploy time
                sub_map: Dict[str, str] = {}
                for var_name, ssm_path in ssm_replacements.items():
                    sub_map[var_name] = f"{{{{resolve:ssm:{ssm_path}}}}}"
                content = Fn.sub(content_json, sub_map)
                print(f"[InQueueFlowStack] Using discovered InQueue flow with {len(ssm_replacements)} SSM substitutions")
            else:
                content = content_json
                print(f"[InQueueFlowStack] Using discovered InQueue flow from {instance_folder}")
        else:
            # Create minimal in-queue flow
            content = json.dumps({
                "Version": "2019-10-30",
                "StartAction": "a",
                "Actions": [
                    {
                        "Identifier": "a",
                        "Type": "MessageParticipant",
                        "Parameters": {"Text": "Thank you for waiting."},
                        "Transitions": {
                            "NextAction": "b",
                            "Errors": [{"NextAction": "b", "ErrorType": "NoMatchingError"}]
                        }
                    },
                    {
                        "Identifier": "b",
                        "Type": "DisconnectParticipant",
                        "Parameters": {},
                        "Transitions": {}
                    }
                ],
            })
            print(f"[InQueueFlowStack] Using default InQueue flow")

        # Use project-prefixed name to avoid conflicts with existing resources
        flow_name = f"{project}-InQueue-Flow"
        inqueue_flow = connect.CfnContactFlow(
            self,
            "InQueueFlow",
            instance_arn=instance_arn,
            name=flow_name,
            description="In-Queue flow for event hooks",
            state="ACTIVE",
            type="CUSTOMER_QUEUE",
            content=content,
        )

        # Store ARN directly for cross-stack references
        self.inqueue_flow_arn = inqueue_flow.attr_contact_flow_arn
        
        # Also create SSM parameter for reference
        self.inqueue_flow_param = ssm.StringParameter(
            self,
            "InQueueFlowParam",
            parameter_name=f"/connect/{project}/{environment_name}/flow/inqueue",
            string_value=inqueue_flow.attr_contact_flow_arn,
            description="InQueue flow ARN",
        )

    def _load_inqueue_flow(self, instance_folder: str) -> Dict[str, Any] | None:
        """Load inqueue flow from resources/connect/instances/{instance}/flows/."""
        flows_path = os.path.join(RESOURCES_DIR, "connect", "instances", instance_folder, "flows")
        if not os.path.isdir(flows_path):
            return None
        
        # Look for inqueue flow files
        inqueue_patterns = ["OCFO-InQueue-Flow.json", "InQueue-Flow.json", "inqueue.json"]
        for pattern in inqueue_patterns:
            file_path = os.path.join(flows_path, pattern)
            if os.path.isfile(file_path):
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    return data
                except Exception:
                    continue
        
        # Search for any file with "inqueue" in name
        for fname in os.listdir(flows_path):
            if "inqueue" in fname.lower() and fname.lower().endswith(".json"):
                file_path = os.path.join(flows_path, fname)
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    return data
                except Exception:
                    continue
        
        return None

    def _process_content(self, data: Dict[str, Any]) -> Tuple[str, Dict[str, str]]:
        """
        Process flow content: extract content block, replace ARNs with placeholders.
        
        Returns:
            Tuple of (JSON string with ${VarN} placeholders, mapping of VarN -> SSM path)
            
        Uses placeholders instead of direct {{resolve:ssm:...}} because CloudFormation
        only resolves dynamic references at the property level, not inside JSON strings.
        The caller should use Fn.sub() with the mapping to enable deploy-time resolution.
        """
        # Get the content block if nested
        if "content" in data and isinstance(data["content"], dict):
            content_obj = data["content"]
        elif "content" in data and isinstance(data["content"], str):
            try:
                content_obj = json.loads(data["content"])
            except Exception:
                content_obj = data
        else:
            content_obj = data
        
        # Collect SSM replacements with placeholders
        ssm_replacements: Dict[str, str] = {}
        counter: List[int] = [0]
        
        def _collect_arns(obj: Any) -> Any:
            if isinstance(obj, str):
                if obj in self._arn_ssm_mappings:
                    var_name = f"SsmArn{counter[0]}"
                    counter[0] += 1
                    ssm_replacements[var_name] = self._arn_ssm_mappings[obj]
                    return f"${{{var_name}}}"
                return obj
            if isinstance(obj, dict):
                return {k: _collect_arns(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_collect_arns(v) for v in obj]
            return obj
        
        processed = _collect_arns(content_obj)
        return json.dumps(processed), ssm_replacements
