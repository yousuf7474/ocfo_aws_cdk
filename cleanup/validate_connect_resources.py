#!/usr/bin/env python3
"""
AWS Connect Resources Validation Script
Validates deployed Connect resources against local resource definitions.
Checks: flows, modules, queues, hours of operations, routing profiles, prompts

Uses multiprocessing for faster execution.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any


@dataclass
class ValidationResult:
    """Stores validation results for a resource."""
    resource_type: str
    resource_name: str
    status: str  # 'OK', 'MISSING', 'NAME_CHANGED', 'CONFIG_DIFF'
    local_config: Optional[Dict] = None
    deployed_config: Optional[Dict] = None
    differences: List[str] = field(default_factory=list)


@dataclass
class InstanceValidation:
    """Stores validation results for an instance."""
    instance_alias: str
    instance_arn: str
    results: List[ValidationResult] = field(default_factory=list)


class ConnectResourceValidator:
    """Validates AWS Connect resources against local definitions."""
    
    def __init__(self, resources_path: str, region: str = "us-east-1", instance_arns: Optional[Dict[str, str]] = None, 
                 aws_profile: Optional[str] = None, account_id: Optional[str] = None):
        self.resources_path = Path(resources_path)
        self.region = region
        self.instances_path = self.resources_path / "connect" / "instances"
        self.validation_results: List[InstanceValidation] = []
        self.instance_arns = instance_arns or {}  # Mapping of instance_alias -> instance_arn
        self.aws_profile = aws_profile
        self.account_id = account_id
        self._deployed_queues_cache: Dict[str, Dict[str, Dict]] = {}  # instance_id -> {queue_name: queue_info}
        self._deployed_modules_cache: Dict[str, Dict[str, Dict]] = {}  # instance_id -> {module_name: module_info}
        
    def run_aws_cli(self, command: List[str]) -> Optional[Dict]:
        """Execute AWS CLI command and return JSON result."""
        try:
            full_cmd = ["aws"] + command + ["--region", self.region, "--output", "json"]
            if self.aws_profile:
                full_cmd.extend(["--profile", self.aws_profile])
            result = subprocess.run(full_cmd, capture_output=True, text=True, timeout=30)
            if result.returncode == 0 and result.stdout.strip():
                return json.loads(result.stdout)
            return None
        except (subprocess.TimeoutExpired, json.JSONDecodeError, Exception) as e:
            print(f"  [ERROR] CLI command failed: {e}")
            return None

    def get_instance_id_from_arn(self, instance_arn: str) -> str:
        """Extract instance ID from ARN."""
        # arn:aws:connect:region:account:instance/instance-id
        return instance_arn.split("/")[-1]
    
    def get_connect_instance_by_alias(self, alias: str) -> Optional[Dict]:
        """Get Connect instance details by alias."""
        instances = self.run_aws_cli(["connect", "list-instances"])
        if instances and "InstanceSummaryList" in instances:
            for inst in instances["InstanceSummaryList"]:
                if inst.get("InstanceAlias") == alias:
                    return inst
        return None

    def list_deployed_contact_flows(self, instance_id: str) -> Dict[str, Dict]:
        """List all deployed contact flows."""
        flows = {}
        next_token = None
        
        while True:
            cmd = ["connect", "list-contact-flows", "--instance-id", instance_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "ContactFlowSummaryList" in result:
                for flow in result["ContactFlowSummaryList"]:
                    flows[flow["Name"]] = flow
                next_token = result.get("NextToken")
                if not next_token:
                    break
            else:
                break
        return flows

    def list_deployed_contact_flow_modules(self, instance_id: str) -> Dict[str, Dict]:
        """List all deployed contact flow modules."""
        modules = {}
        next_token = None
        
        while True:
            cmd = ["connect", "list-contact-flow-modules", "--instance-id", instance_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "ContactFlowModulesSummaryList" in result:
                for module in result["ContactFlowModulesSummaryList"]:
                    modules[module["Name"]] = module
                next_token = result.get("NextToken")
                if not next_token:
                    break
            else:
                break
        return modules

    def list_deployed_queues(self, instance_id: str) -> Dict[str, Dict]:
        """List all deployed queues."""
        queues = {}
        next_token = None
        
        while True:
            cmd = ["connect", "list-queues", "--instance-id", instance_id, "--queue-types", "STANDARD"]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "QueueSummaryList" in result:
                for queue in result["QueueSummaryList"]:
                    queues[queue["Name"]] = queue
                next_token = result.get("NextToken")
                if not next_token:
                    break
            else:
                break
        return queues

    def list_deployed_hours(self, instance_id: str) -> Dict[str, Dict]:
        """List all deployed hours of operation."""
        hours = {}
        next_token = None
        
        while True:
            cmd = ["connect", "list-hours-of-operations", "--instance-id", instance_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "HoursOfOperationSummaryList" in result:
                for hour in result["HoursOfOperationSummaryList"]:
                    hours[hour["Name"]] = hour
                next_token = result.get("NextToken")
                if not next_token:
                    break
            else:
                break
        return hours

    def list_deployed_routing_profiles(self, instance_id: str) -> Dict[str, Dict]:
        """List all deployed routing profiles."""
        profiles = {}
        next_token = None
        
        while True:
            cmd = ["connect", "list-routing-profiles", "--instance-id", instance_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "RoutingProfileSummaryList" in result:
                for profile in result["RoutingProfileSummaryList"]:
                    profiles[profile["Name"]] = profile
                next_token = result.get("NextToken")
                if not next_token:
                    break
            else:
                break
        return profiles

    def list_deployed_prompts(self, instance_id: str) -> Dict[str, Dict]:
        """List all deployed prompts."""
        prompts = {}
        next_token = None
        
        while True:
            cmd = ["connect", "list-prompts", "--instance-id", instance_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "PromptSummaryList" in result:
                for prompt in result["PromptSummaryList"]:
                    prompts[prompt["Name"]] = prompt
                next_token = result.get("NextToken")
                if not next_token:
                    break
            else:
                break
        return prompts

    def get_contact_flow_details(self, instance_id: str, flow_id: str) -> Optional[Dict]:
        """Get detailed contact flow configuration."""
        cmd = ["connect", "describe-contact-flow", "--instance-id", instance_id, "--contact-flow-id", flow_id]
        result = self.run_aws_cli(cmd)
        return result.get("ContactFlow") if result else None

    def get_queue_details(self, instance_id: str, queue_id: str) -> Optional[Dict]:
        """Get detailed queue configuration."""
        cmd = ["connect", "describe-queue", "--instance-id", instance_id, "--queue-id", queue_id]
        result = self.run_aws_cli(cmd)
        return result.get("Queue") if result else None

    def get_hours_details(self, instance_id: str, hours_id: str) -> Optional[Dict]:
        """Get detailed hours of operation configuration."""
        cmd = ["connect", "describe-hours-of-operation", "--instance-id", instance_id, "--hours-of-operation-id", hours_id]
        result = self.run_aws_cli(cmd)
        return result.get("HoursOfOperation") if result else None

    def extract_local_dependencies(self, local_content: Dict) -> Dict[str, List[str]]:
        """Extract dependencies from local flow content by analyzing Actions and Ref placeholders."""
        dependencies = {
            "queues": [],
            "modules": [],
            "lambdas": [],
            "lex_bots": []
        }
        
        if not local_content:
            return dependencies
        
        actions = local_content.get("Actions", [])
        
        for action in actions:
            action_type = action.get("Type", "")
            params = action.get("Parameters", {})
            
            # Extract queue references
            if action_type in ["TransferContactToQueue", "UpdateContactTargetQueue", "CreateCallbackContact"]:
                queue_id = params.get("QueueId", "")
                if queue_id:
                    # Check if it's a Ref placeholder
                    if isinstance(queue_id, dict) and queue_id.get("Ref") == "ConnectQueueId":
                        queue_name = queue_id.get("name", "")
                        if queue_name:
                            dependencies["queues"].append(queue_name)
                    elif isinstance(queue_id, str) and not queue_id.startswith("$."):
                        # Direct queue ID or name
                        dependencies["queues"].append(queue_id)
            
            # Extract module references
            if action_type == "InvokeFlowModule":
                module_id = params.get("FlowModuleId", "")
                if module_id:
                    if isinstance(module_id, dict):
                        # Check for both ConnectFlowId and ConnectModuleId refs
                        ref_type = module_id.get("Ref")
                        if ref_type in ["ConnectFlowId", "ConnectModuleId"]:
                            module_name = module_id.get("name", "")
                            if module_name:
                                dependencies["modules"].append(module_name)
                    elif isinstance(module_id, str) and not module_id.startswith("$."):
                        dependencies["modules"].append(module_id)
            
            # Extract Lambda references
            if action_type == "InvokeLambdaFunction":
                lambda_arn = params.get("LambdaFunctionARN", "")
                if lambda_arn:
                    if isinstance(lambda_arn, dict):
                        # Check for Ref placeholder
                        if lambda_arn.get("Ref") == "LambdaArn":
                            lambda_name = lambda_arn.get("name", "")
                            if lambda_name:
                                dependencies["lambdas"].append(lambda_name)
                        # Check for displayName (from local config)
                        elif "displayName" in lambda_arn:
                            dependencies["lambdas"].append(lambda_arn["displayName"])
                    elif isinstance(lambda_arn, str):
                        if not lambda_arn.startswith("$."):
                            # Extract function name from ARN: arn:aws:lambda:region:account:function:name
                            if ":function:" in lambda_arn:
                                func_name = lambda_arn.split(":function:")[-1].split(":")[0]
                                dependencies["lambdas"].append(func_name)
            
            # Extract Lex bot references
            if action_type == "ConnectParticipantWithLexBot":
                lex_bot = params.get("LexV2Bot", {})
                alias_arn = lex_bot.get("AliasArn", "")
                if alias_arn:
                    if isinstance(alias_arn, dict):
                        # Check for Ref placeholder
                        if alias_arn.get("Ref") == "LexBotAliasArn":
                            bot_name = alias_arn.get("name", "")
                            if bot_name:
                                dependencies["lex_bots"].append(bot_name)
                        # Check for displayName
                        elif "displayName" in alias_arn:
                            dependencies["lex_bots"].append(alias_arn["displayName"])
                    elif isinstance(alias_arn, str):
                        if not alias_arn.startswith("$."):
                            # Extract bot name from alias ARN if possible
                            if "/" in alias_arn:
                                # Try to extract bot name from ARN
                                parts = alias_arn.split("/")
                                if len(parts) >= 2:
                                    # Use bot ID as name (fallback)
                                    dependencies["lex_bots"].append(parts[-1])
        
        # Also check UpdateContactAttributes for Ref placeholders that set attributes
        # These are often used in Flow Variables section to store ARNs/IDs in attributes for later use
        for action in actions:
            if action.get("Type") == "UpdateContactAttributes":
                attrs = action.get("Parameters", {}).get("Attributes", {})
                if isinstance(attrs, dict):
                    for attr_key, attr_value in attrs.items():
                        if isinstance(attr_value, dict):
                            ref_type = attr_value.get("Ref")
                            name = attr_value.get("name", "")
                            if ref_type == "ConnectQueueId" and name:
                                dependencies["queues"].append(name)
                            elif ref_type == "ConnectModuleId" and name:
                                # Module reference in Flow Variables
                                dependencies["modules"].append(name)
                            elif ref_type == "LexBotAliasArn" and name:
                                dependencies["lex_bots"].append(name)
                            elif ref_type == "LambdaArn" and name:
                                dependencies["lambdas"].append(name)
                            elif ref_type == "ConnectFlowId" and name:
                                # Could be a module or flow - we'll check both
                                # For now, treat as module since flows are checked separately
                                dependencies["modules"].append(name)
        
        # Deduplicate
        for key in dependencies:
            dependencies[key] = list(set(dependencies[key]))
        
        return dependencies
    
    def extract_flow_variables_keys(self, flow_content: Dict) -> Dict[str, Dict[str, str]]:
        """Extract Flow Variables keys and map them to resource names from UpdateContactAttributes actions.
        Returns a dict with keys: queues, modules, lex_bots, lambdas, flows
        Each contains a mapping of variable_key -> resource_name
        """
        flow_vars = {
            "queues": {},
            "modules": {},
            "lex_bots": {},
            "lambdas": {},
            "flows": {}
        }
        
        if not flow_content:
            return flow_vars
        
        actions = flow_content.get("Actions", [])
        for action in actions:
            if action.get("Type") == "UpdateContactAttributes":
                attrs = action.get("Parameters", {}).get("Attributes", {})
                if isinstance(attrs, dict):
                    for attr_key, attr_value in attrs.items():
                        if isinstance(attr_value, dict):
                            ref_type = attr_value.get("Ref")
                            name = attr_value.get("name", "")
                            if ref_type == "ConnectQueueId" and name:
                                flow_vars["queues"][attr_key] = name  # Map variable key to resource name
                            elif ref_type == "ConnectModuleId" and name:
                                flow_vars["modules"][attr_key] = name
                            elif ref_type == "LexBotAliasArn" and name:
                                flow_vars["lex_bots"][attr_key] = name
                            elif ref_type == "LambdaArn" and name:
                                flow_vars["lambdas"][attr_key] = name
                            elif ref_type == "ConnectFlowId" and name:
                                flow_vars["flows"][attr_key] = name
        
        return flow_vars

    def extract_deployed_dependencies(self, deployed_content: Dict, instance_id: str,
                                      deployed_queues: Dict[str, Dict], deployed_modules: Dict[str, Dict]) -> Dict[str, List[str]]:
        """Extract dependencies from deployed flow content by analyzing Actions."""
        dependencies = {
            "queues": [],
            "modules": [],
            "lambdas": [],
            "lex_bots": []
        }
        
        actions = deployed_content.get("Actions", [])
        
        for action in actions:
            action_type = action.get("Type", "")
            params = action.get("Parameters", {})
            
            # Extract queue references
            if action_type in ["TransferContactToQueue", "UpdateContactTargetQueue"]:
                queue_id = params.get("QueueId", "")
                if queue_id:
                    # Check if it's a direct ID (not dynamic reference)
                    if not queue_id.startswith("$."):
                        # Look up queue name from deployed queues
                        for q_name, q_info in deployed_queues.items():
                            if q_info.get("Id") == queue_id:
                                dependencies["queues"].append(q_name)
                                break
                    else:
                        # It's a dynamic reference like $.Attributes.SD-VIPQueue
                        # Extract attribute name (last part after last dot)
                        attr_name = queue_id.split(".")[-1] if "." in queue_id else queue_id
                        # Try to match with known queue names (heuristic)
                        for q_name in deployed_queues.keys():
                            if attr_name.replace("-", "").replace("_", "").lower() in q_name.replace("-", "").replace("_", "").lower():
                                dependencies["queues"].append(q_name)
                                break
            
            # Extract module references
            if action_type == "InvokeFlowModule":
                module_id = params.get("FlowModuleId", "")
                if module_id:
                    if not module_id.startswith("$."):
                        # Look up module name from deployed modules
                        for m_name, m_info in deployed_modules.items():
                            if m_info.get("Id") == module_id:
                                dependencies["modules"].append(m_name)
                                break
                    else:
                        # Dynamic reference - extract attribute name
                        attr_name = module_id.split(".")[-1] if "." in module_id else module_id
                        for m_name in deployed_modules.keys():
                            if attr_name.replace("-", "").replace("_", "").lower() in m_name.replace("-", "").replace("_", "").lower():
                                dependencies["modules"].append(m_name)
                                break
            
            # Extract Lambda references
            if action_type == "InvokeLambdaFunction":
                lambda_arn = params.get("LambdaFunctionARN", "")
                if lambda_arn:
                    if isinstance(lambda_arn, dict):
                        # Check for displayName (from local config)
                        if "displayName" in lambda_arn:
                            dependencies["lambdas"].append(lambda_arn["displayName"])
                    elif isinstance(lambda_arn, str):
                        if not lambda_arn.startswith("$."):
                            # Extract function name from ARN: arn:aws:lambda:region:account:function:name
                            if ":function:" in lambda_arn:
                                func_name = lambda_arn.split(":function:")[-1].split(":")[0]
                                dependencies["lambdas"].append(func_name)
            
            # Extract Lex bot references
            if action_type == "ConnectParticipantWithLexBot":
                lex_bot = params.get("LexV2Bot", {})
                alias_arn = lex_bot.get("AliasArn", "")
                if alias_arn:
                    if isinstance(alias_arn, dict):
                        if "displayName" in alias_arn:
                            dependencies["lex_bots"].append(alias_arn["displayName"])
                    elif isinstance(alias_arn, str):
                        if not alias_arn.startswith("$."):
                            # Extract bot name from alias ARN
                            # Format: arn:aws:lex:region:account:bot-alias/alias-id/bot-id
                            if "/" in alias_arn:
                                # Try to get bot name by calling describe-bot-alias
                                bot_name = self._get_bot_name_from_alias_arn(alias_arn)
                                if bot_name:
                                    dependencies["lex_bots"].append(bot_name)
        
        # Also extract from Flow Variables (UpdateContactAttributes) in deployed flow
        for action in actions:
            if action.get("Type") == "UpdateContactAttributes":
                attrs = action.get("Parameters", {}).get("Attributes", {})
                if isinstance(attrs, dict):
                    for attr_key, attr_value in attrs.items():
                        if isinstance(attr_value, str):
                            # Check if it's a dynamic reference to Flow Variables
                            # Format: $.Attributes.VariableName
                            if attr_value.startswith("$.") and "Attributes" in attr_value:
                                # This is referencing a Flow Variable, extract the variable name
                                var_name = attr_value.split(".")[-1] if "." in attr_value else attr_value
                                # Try to match with known resources (heuristic matching)
                                # For queues
                                for q_name in deployed_queues.keys():
                                    if self._normalize_for_comparison(var_name) == self._normalize_for_comparison(q_name):
                                        dependencies["queues"].append(q_name)
                                # For modules
                                for m_name in deployed_modules.keys():
                                    if self._normalize_for_comparison(var_name) == self._normalize_for_comparison(m_name):
                                        dependencies["modules"].append(m_name)
        
        # Deduplicate
        for key in dependencies:
            dependencies[key] = list(set(dependencies[key]))
        
        return dependencies

    def _get_bot_name_from_alias_arn(self, alias_arn: str) -> Optional[str]:
        """Extract bot name from alias ARN by calling AWS API."""
        try:
            # Format: arn:aws:lex:region:account:bot-alias/alias-id/bot-id
            parts = alias_arn.split("/")
            if len(parts) >= 2:
                bot_id = parts[-1]
                alias_id = parts[-2]
                
                # Call describe-bot-alias to get bot name
                cmd = ["lexv2-models", "describe-bot-alias", "--bot-id", bot_id, "--bot-alias-id", alias_id]
                result = self.run_aws_cli(cmd)
                if result and "botAliasName" in result:
                    # We have alias name, but need bot name - try describe-bot
                    bot_result = self.get_bot_details(bot_id)
                    if bot_result and "botName" in bot_result:
                        return bot_result["botName"]
        except Exception:
            pass
        return None

    def get_bot_details(self, bot_id: str) -> Optional[Dict]:
        """Get bot details by ID."""
        cmd = ["lexv2-models", "describe-bot", "--bot-id", bot_id]
        return self.run_aws_cli(cmd)

    def _normalize_identifier(self, identifier: str) -> str:
        """Normalize identifier by converting all non-alphanumeric characters to hyphens.
        This allows matching identifiers like 'Check If Loop1?' with 'Check-If-Loop1-' or 'Send SMS?' with 'Send-SMS-'.
        Converts all non-alphanumeric characters to hyphens, then normalizes multiple hyphens to single hyphen."""
        if not identifier:
            return identifier
        # Convert all non-alphanumeric characters to hyphens
        normalized = re.sub(r'[^a-zA-Z0-9]', '-', identifier)
        # Normalize multiple consecutive hyphens to single hyphen
        normalized = re.sub(r'-+', '-', normalized)
        # Remove leading/trailing hyphens
        normalized = normalized.strip('-')
        return normalized.lower()  # Case-insensitive comparison
    
    def _normalize_resource_name(self, name: str) -> str:
        """Normalize resource name by removing common prefixes for comparison.
        Removes prefixes: ocio-aws-, oft-aws-, ofos-aws-, otr-aws-
        """
        if not name:
            return name
        prefixes = ["ocio-aws-", "oft-aws-", "ofos-aws-", "otr-aws-"]
        name_lower = name.lower()
        for prefix in prefixes:
            if name_lower.startswith(prefix):
                return name[len(prefix):]
        return name
    
    def _normalize_for_comparison(self, name: str) -> str:
        """Normalize a name for comparison by:
        1. Removing prefixes
        2. Converting hyphens and underscores to a standard character
        3. Lowercasing
        4. Removing extra separators
        """
        if not name:
            return ""
        # Remove prefixes
        normalized = self._normalize_resource_name(name)
        # Convert hyphens and underscores to a standard separator (hyphen)
        normalized = normalized.replace('_', '-')
        # Normalize multiple consecutive hyphens
        normalized = re.sub(r'-+', '-', normalized)
        # Remove leading/trailing hyphens and lowercase
        normalized = normalized.strip('-').lower()
        return normalized
    
    def validate_flow_variables_references(self, local_flow: Dict, instance_id: str, 
                                          deployed_queues: Dict[str, Dict], 
                                          deployed_modules: Dict[str, Dict],
                                          deployed_lex_bots: Optional[Dict[str, Dict]] = None,
                                          deployed_lambdas: Optional[Dict[str, Dict]] = None) -> List[str]:
        """Validate that resources referenced in Flow Variables (UpdateContactAttributes) exist.
        
        Checks queues, modules, lex bots, and lambdas referenced in the Flow Variables section.
        Handles hyphen/underscore variations.
        
        Returns list of validation errors/warnings.
        """
        errors = []
        local_content = local_flow.get("content", {})
        if not local_content:
            return errors
        
        actions = local_content.get("Actions", [])
        
        # Extract all Flow Variables references
        flow_vars_deps = {
            "queues": [],
            "modules": [],
            "lex_bots": [],
            "lambdas": []
        }
        
        for action in actions:
            if action.get("Type") == "UpdateContactAttributes":
                attrs = action.get("Parameters", {}).get("Attributes", {})
                if isinstance(attrs, dict):
                    for attr_key, attr_value in attrs.items():
                        if isinstance(attr_value, dict):
                            ref_type = attr_value.get("Ref")
                            name = attr_value.get("name", "")
                            if ref_type == "ConnectQueueId" and name:
                                flow_vars_deps["queues"].append(name)
                            elif ref_type == "ConnectModuleId" and name:
                                flow_vars_deps["modules"].append(name)
                            elif ref_type == "LexBotAliasArn" and name:
                                flow_vars_deps["lex_bots"].append(name)
                            elif ref_type == "LambdaArn" and name:
                                flow_vars_deps["lambdas"].append(name)
                            elif ref_type == "ConnectFlowId" and name:
                                # Could be a module
                                flow_vars_deps["modules"].append(name)
        
        # Validate queues (find_deployed_resource already handles hyphen/underscore variations)
        for queue_name in set(flow_vars_deps["queues"]):
            match = self.find_deployed_resource(queue_name, deployed_queues, "queue")
            if not match:
                errors.append(f"Flow Variable references queue '{queue_name}' that does not exist in deployed instance (checked with hyphen/underscore variations)")
        
        # Validate modules (find_deployed_resource already handles hyphen/underscore variations)
        for module_name in set(flow_vars_deps["modules"]):
            match = self.find_deployed_resource(module_name, deployed_modules, "module")
            if not match:
                errors.append(f"Flow Variable references module '{module_name}' that does not exist in deployed instance (checked with hyphen/underscore variations)")
        
        # Validate Lex bots (if we have deployed bots info)
        if deployed_lex_bots is not None:
            for bot_name in set(flow_vars_deps["lex_bots"]):
                # Lex bot names might need special handling
                # Check exact match and variations
                found = False
                for deployed_bot_name in deployed_lex_bots.keys():
                    # Normalize both names for comparison
                    normalized_local = self._normalize_resource_name(bot_name).lower()
                    normalized_deployed = self._normalize_resource_name(deployed_bot_name).lower()
                    if normalized_local == normalized_deployed:
                        found = True
                        break
                    # Check hyphen/underscore variations
                    local_variations = self._generate_hyphen_underscore_variations(normalized_local)
                    for variation in local_variations:
                        if variation == normalized_deployed:
                            found = True
                            break
                    if found:
                        break
                if not found:
                    errors.append(f"Flow Variable references Lex bot '{bot_name}' that may not exist in deployed instance")
        
        # Validate Lambdas (if we have deployed lambdas info)
        if deployed_lambdas is not None:
            for lambda_name in set(flow_vars_deps["lambdas"]):
                # Lambda names might need special handling
                found = False
                for deployed_lambda_name in deployed_lambdas.keys():
                    # Normalize both names for comparison
                    normalized_local = lambda_name.lower()
                    normalized_deployed = deployed_lambda_name.lower()
                    if normalized_local == normalized_deployed:
                        found = True
                        break
                    # Check hyphen/underscore variations
                    local_variations = self._generate_hyphen_underscore_variations(normalized_local)
                    for variation in local_variations:
                        if variation == normalized_deployed:
                            found = True
                            break
                    if found:
                        break
                if not found:
                    errors.append(f"Flow Variable references Lambda '{lambda_name}' that may not exist in deployed instance")
        
        return errors

    def compare_flow_content(self, local_flow: Dict, deployed_flow: Dict, instance_id: str) -> List[str]:
        """Compare local and deployed flow content for differences.
        
        Local file structure:
        {
            "logicalName": "...",      # local-only metadata
            "name": "...",             # local-only metadata  
            "description": "...",      # local-only metadata
            "type": "...",             # local-only metadata
            "tags": {},                # local-only metadata
            "dependencies": {...},     # local-only helper field
            "content": {...}           # THE ACTUAL FLOW - compare this with deployed
        }
        
        Deployed structure (from AWS API):
        {
            "Name": "...",
            "Description": "...",
            "Type": "...",
            "Content": "{...}"         # JSON string of the actual flow
        }
        """
        differences = []
        
        # Get the actual flow content from local (inside "content" key)
        local_content = local_flow.get("content", {})
        
        # Get deployed content (parse the JSON string in "Content" key)
        deployed_content = None
        if "Content" in deployed_flow:
            try:
                content_str = deployed_flow.get("Content", "{}")
                deployed_content = json.loads(content_str) if isinstance(content_str, str) else content_str
            except (json.JSONDecodeError, TypeError):
                deployed_content = {}
        
        if not local_content:
            differences.append("Local flow has no 'content' key - cannot compare")
            return differences
        
        if not deployed_content:
            differences.append("Could not parse deployed flow Content")
            return differences
        
        try:
            # Compare StartAction (normalize for comparison)
            local_start = local_content.get("StartAction", "")
            deployed_start = deployed_content.get("StartAction", "")
            if self._normalize_identifier(local_start) != self._normalize_identifier(deployed_start):
                differences.append(f"StartAction mismatch: local='{local_start}' vs deployed='{deployed_start}'")
            
            # Compare action counts
            local_actions = local_content.get("Actions", [])
            deployed_actions = deployed_content.get("Actions", [])
            
            if len(local_actions) != len(deployed_actions):
                differences.append(f"Action count mismatch: local={len(local_actions)} vs deployed={len(deployed_actions)}")
            
            # Build action maps by normalized Identifier for detailed comparison
            # Create both normalized and original mappings
            local_action_map = {}
            local_normalized_map = {}  # normalized identifier -> original identifier
            for action in local_actions:
                orig_ident = action.get("Identifier", "")
                norm_ident = self._normalize_identifier(orig_ident)
                local_action_map[orig_ident] = action
                local_normalized_map[norm_ident] = orig_ident
            
            deployed_action_map = {}
            deployed_normalized_map = {}  # normalized identifier -> original identifier
            for action in deployed_actions:
                orig_ident = action.get("Identifier", "")
                norm_ident = self._normalize_identifier(orig_ident)
                deployed_action_map[orig_ident] = action
                deployed_normalized_map[norm_ident] = orig_ident
            
            # Check for missing/extra actions by normalized Identifier
            local_normalized_identifiers = set(local_normalized_map.keys())
            deployed_normalized_identifiers = set(deployed_normalized_map.keys())
            
            missing_normalized = local_normalized_identifiers - deployed_normalized_identifiers
            extra_normalized = deployed_normalized_identifiers - local_normalized_identifiers
            
            # Convert back to original identifiers for reporting
            missing_identifiers = [local_normalized_map[n] for n in missing_normalized]
            extra_identifiers = [deployed_normalized_map[n] for n in extra_normalized]
            
            if missing_identifiers:
                differences.append(f"Missing actions in deployed (by Identifier): {list(missing_identifiers)}")
            if extra_identifiers:
                differences.append(f"Extra actions in deployed (by Identifier): {list(extra_identifiers)}")
            
            # Compare action types for actions that exist in both (using normalized matching)
            common_normalized = local_normalized_identifiers & deployed_normalized_identifiers
            for norm_ident in common_normalized:
                local_orig_ident = local_normalized_map[norm_ident]
                deployed_orig_ident = deployed_normalized_map[norm_ident]
                
                local_action = local_action_map[local_orig_ident]
                deployed_action = deployed_action_map[deployed_orig_ident]
                
                local_type = local_action.get("Type", "")
                deployed_type = deployed_action.get("Type", "")
                
                if local_type != deployed_type:
                    differences.append(f"Action '{local_orig_ident}' (deployed: '{deployed_orig_ident}') type mismatch: local='{local_type}' vs deployed='{deployed_type}'")
            
            # Check for missing action types overall
            local_action_types = set(a.get("Type", "") for a in local_actions)
            deployed_action_types = set(a.get("Type", "") for a in deployed_actions)
            
            missing_types = local_action_types - deployed_action_types
            extra_types = deployed_action_types - local_action_types
            
            if missing_types:
                differences.append(f"Missing action types in deployed: {missing_types}")
            if extra_types:
                differences.append(f"Extra action types in deployed: {extra_types}")
            
            # Use the local "dependencies" helper field to verify dependencies exist in deployed content
            local_deps = local_flow.get("dependencies", {})
            
            # Extract what's actually referenced in the deployed content
            deployed_deps = self.extract_deployed_dependencies(
                deployed_content, 
                instance_id,
                self._deployed_queues_cache.get(instance_id, {}),
                self._deployed_modules_cache.get(instance_id, {})
            )
            
            # Extract what's actually referenced in the local flow content (not just dependencies field)
            local_content = local_flow.get("content", {})
            local_content_deps = self.extract_local_dependencies(local_content)
            
            # Compare queues - use improved matching that handles hyphen/underscore variations
            local_queues = set(local_deps.get("queues", []))
            local_content_queues = set(local_content_deps.get("queues", []))
            # Combine dependencies field and actual content references
            all_local_queues = local_queues | local_content_queues
            
            # Get deployed queues from cache (actual deployed queue names)
            deployed_queues_dict = self._deployed_queues_cache.get(instance_id, {})
            deployed_queue_names = set(deployed_queues_dict.keys())
            
            # Check each local queue against deployed queues using improved matching
            missing_queues = []
            for local_queue in all_local_queues:
                # Use find_deployed_resource to check if queue exists (handles all variations)
                match_result = self.find_deployed_resource(local_queue, deployed_queues_dict, "queue")
                if not match_result:
                    missing_queues.append(local_queue)
            
            if missing_queues:
                # Also get what was found in deployed flow content for reference
                deployed_deps_queues = deployed_deps.get("queues", [])
                deployed_queues_list = sorted(list(deployed_queue_names))
                differences.append(f"Missing queue dependencies in deployed: {sorted(missing_queues)} | Local queues in flow: {sorted(list(all_local_queues))} | Deployed queues available: {deployed_queues_list} | Queues found in deployed flow content: {sorted(deployed_deps_queues)}")
            
            # Compare modules - use improved matching that handles hyphen/underscore variations
            local_modules = set(local_deps.get("modules", []))
            local_content_modules = set(local_content_deps.get("modules", []))
            all_local_modules = local_modules | local_content_modules
            
            # Extract Flow Variables from both local and deployed flows
            local_flow_vars = self.extract_flow_variables_keys(local_content)
            deployed_flow_vars = self.extract_flow_variables_keys(deployed_content)
            
            # Get deployed modules from cache (actual deployed module names)
            deployed_modules_dict = self._deployed_modules_cache.get(instance_id, {})
            deployed_module_names = set(deployed_modules_dict.keys())
            
            # Check each local module against deployed modules using improved matching
            missing_modules = []
            for local_module in all_local_modules:
                # Use find_deployed_resource to check if module exists (handles all variations)
                match_result = self.find_deployed_resource(local_module, deployed_modules_dict, "module")
                if not match_result:
                    # Check if this module is referenced in Flow Variables of deployed flow
                    # Find the Flow Variable key that references this module in local flow
                    local_module_in_flow_vars = False
                    local_flow_vars_modules = local_flow_vars.get("modules", {})
                    deployed_flow_vars_modules = deployed_flow_vars.get("modules", {})
                    
                    # Check if any Flow Variable key in local flow that references this module
                    # also exists in deployed flow Flow Variables
                    for var_key, resource_name in local_flow_vars_modules.items():
                        if resource_name == local_module:
                            # This variable key references our module - check if it exists in deployed
                            if var_key in deployed_flow_vars_modules:
                                local_module_in_flow_vars = True
                                break
                    
                    # If not found in Flow Variables, it's truly missing
                    if not local_module_in_flow_vars:
                        missing_modules.append(local_module)
            
            if missing_modules:
                # Also get what was found in deployed flow content for reference
                deployed_deps_modules = deployed_deps.get("modules", [])
                deployed_modules_list = sorted(list(deployed_module_names))
                differences.append(f"Missing module dependencies in deployed: {sorted(missing_modules)} | Local modules in flow: {sorted(list(all_local_modules))} | Deployed modules available: {deployed_modules_list} | Modules found in deployed flow content: {sorted(deployed_deps_modules)}")
            
            # Compare Lex bots - check Flow Variables in deployed flow
            local_lex_bots = set()
            for bot in local_deps.get("lexBots", []):
                if isinstance(bot, dict):
                    local_lex_bots.add(bot.get("name", ""))
                else:
                    local_lex_bots.add(bot)
            
            local_content_lex_bots = set(local_content_deps.get("lex_bots", []))
            all_local_lex_bots = local_lex_bots | local_content_lex_bots
            
            deployed_lex_bots = set(deployed_deps.get("lex_bots", []))
            missing_lex_bots = []
            for local_bot in all_local_lex_bots:
                if local_bot not in deployed_lex_bots:
                    # Check if this bot is referenced in Flow Variables of deployed flow
                    local_bot_in_flow_vars = False
                    local_flow_vars_lex_bots = local_flow_vars.get("lex_bots", {})
                    deployed_flow_vars_lex_bots = deployed_flow_vars.get("lex_bots", {})
                    
                    # Check if any Flow Variable key in local flow that references this bot
                    # also exists in deployed flow Flow Variables
                    for var_key, resource_name in local_flow_vars_lex_bots.items():
                        if resource_name == local_bot:
                            # This variable key references our bot - check if it exists in deployed
                            if var_key in deployed_flow_vars_lex_bots:
                                local_bot_in_flow_vars = True
                                break
                    
                    # If not found in Flow Variables, it's truly missing
                    if not local_bot_in_flow_vars:
                        missing_lex_bots.append(local_bot)
            
            if missing_lex_bots:
                deployed_lex_bots_list = sorted(list(deployed_lex_bots))
                differences.append(f"Missing Lex bot dependencies in deployed: {sorted(missing_lex_bots)} | Local Lex bots in flow: {sorted(list(all_local_lex_bots))} | Deployed Lex bots in flow: {deployed_lex_bots_list}")
            
            # Compare Lambdas - check Flow Variables in deployed flow
            local_lambdas = set(local_deps.get("lambdas", []))
            local_content_lambdas = set(local_content_deps.get("lambdas", []))
            all_local_lambdas = local_lambdas | local_content_lambdas
            
            deployed_lambdas = set(deployed_deps.get("lambdas", []))
            missing_lambdas = []
            for local_lambda in all_local_lambdas:
                if local_lambda not in deployed_lambdas:
                    # Check if this lambda is referenced in Flow Variables of deployed flow
                    local_lambda_in_flow_vars = False
                    local_flow_vars_lambdas = local_flow_vars.get("lambdas", {})
                    deployed_flow_vars_lambdas = deployed_flow_vars.get("lambdas", {})
                    
                    # Check if any Flow Variable key in local flow that references this lambda
                    # also exists in deployed flow Flow Variables
                    for var_key, resource_name in local_flow_vars_lambdas.items():
                        if resource_name == local_lambda:
                            # This variable key references our lambda - check if it exists in deployed
                            if var_key in deployed_flow_vars_lambdas:
                                local_lambda_in_flow_vars = True
                                break
                    
                    # If not found in Flow Variables, it's truly missing
                    if not local_lambda_in_flow_vars:
                        missing_lambdas.append(local_lambda)
            
            if missing_lambdas:
                deployed_lambdas_list = sorted(list(deployed_lambdas))
                differences.append(f"Missing Lambda dependencies in deployed: {sorted(missing_lambdas)} | Local Lambdas in flow: {sorted(list(all_local_lambdas))} | Deployed Lambdas in flow: {deployed_lambdas_list}")
                    
        except Exception as e:
            differences.append(f"Error comparing flow content: {e}")
        
        return differences

    def compare_queue_config(self, local_queue: Dict, deployed_queue: Dict) -> List[str]:
        """Compare local and deployed queue configuration.
        Note: Description differences are ignored (treated as warnings, not differences)."""
        differences = []
        
        # Description differences are ignored - not added to differences list
        local_desc = local_queue.get("description", "")
        deployed_desc = deployed_queue.get("Description", "")
        if local_desc != deployed_desc:
            # Log as warning but don't treat as a difference
            pass  # Description mismatches are ignored per user request
        
        local_max = local_queue.get("maxContacts", 0)
        deployed_max = deployed_queue.get("MaxContacts", 0)
        if local_max != deployed_max:
            differences.append(f"MaxContacts mismatch: local={local_max} vs deployed={deployed_max}")
        
        return differences

    def compare_hours_config(self, local_hours: Dict, deployed_hours: Dict) -> List[str]:
        """Compare local and deployed hours of operation configuration."""
        differences = []
        
        local_tz = local_hours.get("timeZone", "")
        deployed_tz = deployed_hours.get("TimeZone", "")
        if local_tz != deployed_tz:
            differences.append(f"TimeZone mismatch: local='{local_tz}' vs deployed='{deployed_tz}'")
        
        local_config = local_hours.get("config", [])
        deployed_config = deployed_hours.get("Config", [])
        
        if len(local_config) != len(deployed_config):
            differences.append(f"Hours config count mismatch: local={len(local_config)} vs deployed={len(deployed_config)}")
        
        # Compare each day
        local_days = {c["day"]: c for c in local_config}
        deployed_days = {c["Day"]: c for c in deployed_config}
        
        for day, local_day_config in local_days.items():
            if day not in deployed_days:
                differences.append(f"Day {day} missing in deployed config")
            else:
                deployed_day_config = deployed_days[day]
                local_start = local_day_config.get("startTime", {})
                deployed_start = deployed_day_config.get("StartTime", {})
                local_end = local_day_config.get("endTime", {})
                deployed_end = deployed_day_config.get("EndTime", {})
                
                if (local_start.get("hours") != deployed_start.get("Hours") or
                    local_start.get("minutes") != deployed_start.get("Minutes")):
                    differences.append(f"Day {day} start time mismatch")
                
                if (local_end.get("hours") != deployed_end.get("Hours") or
                    local_end.get("minutes") != deployed_end.get("Minutes")):
                    differences.append(f"Day {day} end time mismatch")
        
        return differences

    def find_matching_instance_arn(self, directory_name: str) -> Optional[str]:
        """Find matching instance ARN by checking if directory name matches any provided alias (flexible matching)."""
        if not self.instance_arns:
            return None
        
        # First try exact match
        if directory_name in self.instance_arns:
            return self.instance_arns[directory_name]
        
        # Try partial match - check if directory name is contained in any provided alias
        # This handles cases like directory "ocio-aws-test" matching alias "ocio-aws-test-c87af9d6"
        for alias, arn in self.instance_arns.items():
            if directory_name in alias:
                return arn
        
        # Try reverse - check if any provided alias is contained in directory name
        for alias, arn in self.instance_arns.items():
            if alias in directory_name:
                return arn
        
        # If only one ARN provided, use it (user might have provided one ARN for all directories)
        if len(self.instance_arns) == 1:
            return list(self.instance_arns.values())[0]
        
        return None

    def _generate_hyphen_underscore_variations(self, name: str) -> List[str]:
        """Generate variations of a name by replacing hyphens with underscores and vice versa.
        
        For example: 'abc-xyz' -> ['abc_xyz'], 'abc_xyz' -> ['abc-xyz']
        """
        variations = []
        if '-' in name:
            variations.append(name.replace('-', '_'))
        if '_' in name:
            variations.append(name.replace('_', '-'))
        return variations
    
    def find_deployed_resource(self, local_name: str, deployed_resources: Dict[str, Dict], resource_type: str = "") -> Optional[tuple]:
        """Find a deployed resource by checking exact name and variations with prefixes.
        
        Checks for:
        - Exact match (case-sensitive)
        - Case-insensitive match
        - With prefixes: ocio-aws-, oft-aws-, ofos-aws-, otr-aws-
        - Hyphen/underscore variations (abc-xyz matches abc_xyz)
        - Normalized comparison (removes prefixes, handles variations)
        
        Returns: (deployed_name, deployed_resource_dict) or None
        """
        if not deployed_resources:
            return None
        
        # Normalize local name (remove prefix, lowercase for comparison)
        local_normalized = self._normalize_resource_name(local_name).lower()
        
        # Generate hyphen/underscore variations for the local name
        local_variations = self._generate_hyphen_underscore_variations(local_name)
        all_local_names = [local_name] + local_variations
        all_local_normalized = [local_normalized] + [self._normalize_resource_name(v).lower() for v in local_variations]
        
        # Try exact match first (including variations) - case-sensitive
        for name_to_check in all_local_names:
            if name_to_check in deployed_resources:
                return (name_to_check, deployed_resources[name_to_check])
        
        # Try case-insensitive exact match
        for deployed_name in deployed_resources.keys():
            if deployed_name.lower() == local_name.lower():
                return (deployed_name, deployed_resources[deployed_name])
        
        # Try with prefixes (exact match)
        prefixes = ["ocio-aws-", "oft-aws-", "ofos-aws-", "otr-aws-"]
        for prefix in prefixes:
            for name_to_check in all_local_names:
                prefixed_name = f"{prefix}{name_to_check}"
                if prefixed_name in deployed_resources:
                    return (prefixed_name, deployed_resources[prefixed_name])
                # Case-insensitive prefix match
                for deployed_name in deployed_resources.keys():
                    if deployed_name.lower() == prefixed_name.lower():
                        return (deployed_name, deployed_resources[deployed_name])
        
        # Try normalized comparison (handles prefixes and hyphen/underscore variations)
        local_compare_normalized = self._normalize_for_comparison(local_name)
        # Remove separators for substring matching (e.g., "broadcastmodule" matches "sd-broadcast-module")
        local_compare_no_sep = local_compare_normalized.replace('-', '').replace('_', '')
        
        for deployed_name, deployed_resource in deployed_resources.items():
            deployed_compare_normalized = self._normalize_for_comparison(deployed_name)
            deployed_compare_no_sep = deployed_compare_normalized.replace('-', '').replace('_', '')
            
            # Check if normalized names match (treats hyphens and underscores as equivalent)
            if local_compare_normalized == deployed_compare_normalized:
                return (deployed_name, deployed_resource)
            
            # Check if one contains the other (handles cases like "BroadcastModule" vs "OCIO-SD-Broadcast-Module")
            # Remove separators and check if core names match
            if local_compare_no_sep == deployed_compare_no_sep:
                return (deployed_name, deployed_resource)
            
            # Check if one normalized name contains the other (substring match)
            if local_compare_no_sep in deployed_compare_no_sep or deployed_compare_no_sep in local_compare_no_sep:
                # Make sure it's a meaningful match (not just a single character)
                if len(local_compare_no_sep) >= 5 and len(deployed_compare_no_sep) >= 5:
                    return (deployed_name, deployed_resource)
            
            # Also check variations
            for local_variation in all_local_names:
                local_variation_compare = self._normalize_for_comparison(local_variation)
                if local_variation_compare == deployed_compare_normalized:
                    return (deployed_name, deployed_resource)
                local_variation_no_sep = local_variation_compare.replace('-', '').replace('_', '')
                if local_variation_no_sep == deployed_compare_no_sep:
                    return (deployed_name, deployed_resource)
        
        # Try if local name already has a prefix, check without it
        for prefix in prefixes:
            for name_to_check in all_local_names:
                if name_to_check.lower().startswith(prefix.lower()):
                    name_without_prefix = name_to_check[len(prefix):]
                    name_without_prefix_norm = self._normalize_resource_name(name_without_prefix).lower()
                    
                    # Check exact match without prefix
                    if name_without_prefix in deployed_resources:
                        return (name_without_prefix, deployed_resources[name_without_prefix])
                    
                    # Check normalized match without prefix (treats hyphens/underscores as equivalent)
                    name_without_prefix_compare = self._normalize_for_comparison(name_without_prefix)
                    for deployed_name, deployed_resource in deployed_resources.items():
                        deployed_compare = self._normalize_for_comparison(deployed_name)
                        if name_without_prefix_compare == deployed_compare:
                            return (deployed_name, deployed_resource)
                    
                    # Also check hyphen/underscore variations of the name without prefix
                    name_variations = self._generate_hyphen_underscore_variations(name_without_prefix)
                    for variation in name_variations:
                        if variation in deployed_resources:
                            return (variation, deployed_resources[variation])
                        variation_compare = self._normalize_for_comparison(variation)
                        for deployed_name, deployed_resource in deployed_resources.items():
                            deployed_compare = self._normalize_for_comparison(deployed_name)
                            if variation_compare == deployed_compare:
                                return (deployed_name, deployed_resource)
        
        return None

    def validate_instance(self, instance_dir: Path) -> InstanceValidation:
        """Validate all resources for a Connect instance."""
        manifest_path = instance_dir / "manifest.json"
        if not manifest_path.exists():
            print(f"  [WARNING] No manifest.json found in {instance_dir}")
            return InstanceValidation(instance_alias=instance_dir.name, instance_arn="")
        
        with open(manifest_path, 'r') as f:
            manifest = json.load(f)
        
        instance_alias = instance_dir.name
        print(f"\n{'='*60}")
        print(f"Validating Connect Instance: {instance_alias}")
        print(f"{'='*60}")
        
        # Find matching instance ARN (flexible matching)
        instance_arn = self.find_matching_instance_arn(instance_alias)
        
        if instance_arn:
            # Use provided ARN directly - don't check if alias matches
            print(f"  Using provided instance ARN: {instance_arn}")
            instance_id = self.get_instance_id_from_arn(instance_arn)
            instance = {"Id": instance_id, "Arn": instance_arn}
        else:
            # Try to discover instance by alias (fallback)
            instance = self.get_connect_instance_by_alias(instance_alias)
            if not instance:
                print(f"  [ERROR] Instance '{instance_alias}' not found in AWS and no matching ARN provided")
                print(f"  [INFO] Use --instance-arn '<alias>=<arn>' to specify the instance ARN")
                return InstanceValidation(
                    instance_alias=instance_alias,
                    instance_arn="",
                    results=[ValidationResult("INSTANCE", instance_alias, "MISSING")]
                )
            instance_id = instance["Id"]
            instance_arn = instance["Arn"]
        instance_validation = InstanceValidation(instance_alias=instance_alias, instance_arn=instance_arn)
        
        # Fetch all deployed resources in parallel
        print("\n  Fetching deployed resources...")
        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = {
                executor.submit(self.list_deployed_contact_flows, instance_id): "flows",
                executor.submit(self.list_deployed_contact_flow_modules, instance_id): "modules",
                executor.submit(self.list_deployed_queues, instance_id): "queues",
                executor.submit(self.list_deployed_hours, instance_id): "hours",
                executor.submit(self.list_deployed_routing_profiles, instance_id): "routing_profiles",
                executor.submit(self.list_deployed_prompts, instance_id): "prompts",
            }
            
            deployed_resources = {}
            for future in as_completed(futures):
                resource_type = futures[future]
                try:
                    deployed_resources[resource_type] = future.result()
                    print(f"    ✓ Found {len(deployed_resources[resource_type])} deployed {resource_type}")
                    # Cache queues and modules for dependency extraction
                    if resource_type == "queues":
                        self._deployed_queues_cache[instance_id] = deployed_resources[resource_type]
                    elif resource_type == "modules":
                        self._deployed_modules_cache[instance_id] = deployed_resources[resource_type]
                except Exception as e:
                    print(f"    ✗ Error fetching {resource_type}: {e}")
                    deployed_resources[resource_type] = {}
        
        # Validate Flows
        print("\n  Validating Flows...")
        flows_dir = instance_dir / "flows"
        if flows_dir.exists():
            for flow_file in flows_dir.glob("*.json"):
                with open(flow_file, 'r') as f:
                    local_flow = json.load(f)
                flow_name = local_flow.get("name", flow_file.stem)
                
                match_result = self.find_deployed_resource(flow_name, deployed_resources["flows"], "flow")
                if match_result:
                    deployed_name, deployed = match_result
                    # Get detailed flow config
                    flow_details = self.get_contact_flow_details(instance_id, deployed["Id"])
                    if flow_details:
                        diffs = self.compare_flow_content(local_flow, flow_details, instance_id)
                        status = "CONFIG_DIFF" if diffs else "OK"
                    else:
                        diffs = ["Could not fetch flow details"]
                        status = "CONFIG_DIFF"
                    
                    if deployed_name != flow_name:
                        diffs = diffs or []
                        diffs.append(f"Name difference: local='{flow_name}' vs deployed='{deployed_name}'")
                        status = "CONFIG_DIFF" if diffs else "OK"
                    
                    instance_validation.results.append(ValidationResult(
                        resource_type="FLOW",
                        resource_name=flow_name,
                        status=status,
                        local_config=local_flow,
                        deployed_config=flow_details,
                        differences=diffs
                    ))
                    if status == "OK":
                        print(f"    ✓ Flow '{flow_name}' - OK")
                    else:
                        print(f"    ⚠ Flow '{flow_name}' - {len(diffs)} differences")
                else:
                    instance_validation.results.append(ValidationResult(
                        resource_type="FLOW",
                        resource_name=flow_name,
                        status="MISSING",
                        local_config=local_flow,
                        differences=["Flow not found in deployed instance"]
                    ))
                    print(f"    ✗ Flow '{flow_name}' - MISSING")
        
        # Validate Modules
        print("\n  Validating Modules...")
        modules_dir = instance_dir / "modules"
        if modules_dir.exists():
            for module_file in modules_dir.glob("*.json"):
                with open(module_file, 'r') as f:
                    local_module = json.load(f)
                module_name = local_module.get("name", module_file.stem)
                
                match_result = self.find_deployed_resource(module_name, deployed_resources["modules"], "module")
                if match_result:
                    deployed_name, deployed = match_result
                    diffs = []
                    if deployed_name != module_name:
                        diffs.append(f"Name difference: local='{module_name}' vs deployed='{deployed_name}'")
                    
                    instance_validation.results.append(ValidationResult(
                        resource_type="MODULE",
                        resource_name=module_name,
                        status="CONFIG_DIFF" if diffs else "OK",
                        local_config=local_module,
                        differences=diffs
                    ))
                    if not diffs:
                        print(f"    ✓ Module '{module_name}' - OK")
                    else:
                        print(f"    ⚠ Module '{module_name}' - {len(diffs)} differences")
                else:
                    instance_validation.results.append(ValidationResult(
                        resource_type="MODULE",
                        resource_name=module_name,
                        status="MISSING",
                        local_config=local_module,
                        differences=["Module not found in deployed instance"]
                    ))
                    print(f"    ✗ Module '{module_name}' - MISSING")
        
        # Validate Queues
        print("\n  Validating Queues...")
        queues_dir = instance_dir / "queues"
        if queues_dir.exists():
            for queue_file in queues_dir.glob("*.json"):
                with open(queue_file, 'r') as f:
                    local_queue = json.load(f)
                queue_name = local_queue.get("name", queue_file.stem)
                
                match_result = self.find_deployed_resource(queue_name, deployed_resources["queues"], "queue")
                if match_result:
                    deployed_name, deployed = match_result
                    queue_details = self.get_queue_details(instance_id, deployed["Id"])
                    if queue_details:
                        diffs = self.compare_queue_config(local_queue, queue_details)
                        status = "CONFIG_DIFF" if diffs else "OK"
                    else:
                        diffs = ["Could not fetch queue details"]
                        status = "CONFIG_DIFF"
                    
                    if deployed_name != queue_name:
                        diffs = diffs or []
                        diffs.append(f"Name difference: local='{queue_name}' vs deployed='{deployed_name}'")
                        status = "CONFIG_DIFF"
                    
                    instance_validation.results.append(ValidationResult(
                        resource_type="QUEUE",
                        resource_name=queue_name,
                        status=status,
                        local_config=local_queue,
                        deployed_config=queue_details,
                        differences=diffs
                    ))
                    if status == "OK":
                        print(f"    ✓ Queue '{queue_name}' - OK")
                    else:
                        print(f"    ⚠ Queue '{queue_name}' - {len(diffs)} differences")
                else:
                    instance_validation.results.append(ValidationResult(
                        resource_type="QUEUE",
                        resource_name=queue_name,
                        status="MISSING",
                        local_config=local_queue,
                        differences=["Queue not found in deployed instance"]
                    ))
                    print(f"    ✗ Queue '{queue_name}' - MISSING")
        
        # Validate Hours of Operation
        print("\n  Validating Hours of Operation...")
        hours_dir = instance_dir / "hours"
        if hours_dir.exists():
            for hours_file in hours_dir.glob("*.json"):
                with open(hours_file, 'r') as f:
                    local_hours = json.load(f)
                hours_name = local_hours.get("name", hours_file.stem)
                
                match_result = self.find_deployed_resource(hours_name, deployed_resources["hours"], "hours")
                if match_result:
                    deployed_name, deployed = match_result
                    hours_details = self.get_hours_details(instance_id, deployed["Id"])
                    if hours_details:
                        diffs = self.compare_hours_config(local_hours, hours_details)
                        status = "CONFIG_DIFF" if diffs else "OK"
                    else:
                        diffs = ["Could not fetch hours details"]
                        status = "CONFIG_DIFF"
                    
                    if deployed_name != hours_name:
                        diffs = diffs or []
                        diffs.append(f"Name difference: local='{hours_name}' vs deployed='{deployed_name}'")
                        status = "CONFIG_DIFF"
                    
                    instance_validation.results.append(ValidationResult(
                        resource_type="HOURS",
                        resource_name=hours_name,
                        status=status,
                        local_config=local_hours,
                        deployed_config=hours_details,
                        differences=diffs
                    ))
                    if status == "OK":
                        print(f"    ✓ Hours '{hours_name}' - OK")
                    else:
                        print(f"    ⚠ Hours '{hours_name}' - {len(diffs)} differences")
                else:
                    instance_validation.results.append(ValidationResult(
                        resource_type="HOURS",
                        resource_name=hours_name,
                        status="MISSING",
                        local_config=local_hours,
                        differences=["Hours of operation not found in deployed instance"]
                    ))
                    print(f"    ✗ Hours '{hours_name}' - MISSING")
        
        # Validate Routing Profiles
        print("\n  Validating Routing Profiles...")
        rp_dir = instance_dir / "routing_profiles"
        if rp_dir.exists():
            for rp_file in rp_dir.glob("*.json"):
                with open(rp_file, 'r') as f:
                    local_rp = json.load(f)
                rp_name = local_rp.get("name", rp_file.stem)
                
                if rp_name in deployed_resources["routing_profiles"]:
                    instance_validation.results.append(ValidationResult(
                        resource_type="ROUTING_PROFILE",
                        resource_name=rp_name,
                        status="OK",
                        local_config=local_rp
                    ))
                    print(f"    ✓ Routing Profile '{rp_name}' - OK")
                else:
                    instance_validation.results.append(ValidationResult(
                        resource_type="ROUTING_PROFILE",
                        resource_name=rp_name,
                        status="MISSING",
                        local_config=local_rp,
                        differences=["Routing profile not found in deployed instance"]
                    ))
                    print(f"    ✗ Routing Profile '{rp_name}' - MISSING")
        
        # Validate Prompts
        print("\n  Validating Prompts...")
        prompts_dir = instance_dir / "prompts"
        if prompts_dir.exists():
            for prompt_file in prompts_dir.glob("*.json"):
                with open(prompt_file, 'r') as f:
                    local_prompt = json.load(f)
                prompt_name = local_prompt.get("name", prompt_file.stem)
                
                if prompt_name in deployed_resources["prompts"]:
                    instance_validation.results.append(ValidationResult(
                        resource_type="PROMPT",
                        resource_name=prompt_name,
                        status="OK",
                        local_config=local_prompt
                    ))
                    print(f"    ✓ Prompt '{prompt_name}' - OK")
                else:
                    instance_validation.results.append(ValidationResult(
                        resource_type="PROMPT",
                        resource_name=prompt_name,
                        status="MISSING",
                        local_config=local_prompt,
                        differences=["Prompt not found in deployed instance"]
                    ))
                    print(f"    ✗ Prompt '{prompt_name}' - MISSING")
        
        return instance_validation

    def validate_all(self) -> List[InstanceValidation]:
        """Validate all Connect instances."""
        if not self.instances_path.exists():
            print(f"[ERROR] Instances path not found: {self.instances_path}")
            return []
        
        instance_dirs = [d for d in self.instances_path.iterdir() if d.is_dir()]
        
        print(f"\nFound {len(instance_dirs)} Connect instances to validate")
        
        # Process instances in parallel
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {executor.submit(self.validate_instance, inst_dir): inst_dir 
                      for inst_dir in instance_dirs}
            
            for future in as_completed(futures):
                try:
                    result = future.result()
                    self.validation_results.append(result)
                except Exception as e:
                    inst_dir = futures[future]
                    print(f"[ERROR] Failed to validate {inst_dir.name}: {e}")
        
        return self.validation_results

    def generate_report(self) -> Dict:
        """Generate a validation report."""
        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "total_instances": len(self.validation_results),
                "total_resources": 0,
                "ok": 0,
                "missing": 0,
                "config_diff": 0
            },
            "instances": []
        }
        
        for inst_val in self.validation_results:
            instance_report = {
                "alias": inst_val.instance_alias,
                "arn": inst_val.instance_arn,
                "resources": {
                    "ok": [],
                    "missing": [],
                    "config_diff": []
                }
            }
            
            for result in inst_val.results:
                report["summary"]["total_resources"] += 1
                resource_info = {
                    "type": result.resource_type,
                    "name": result.resource_name,
                    "differences": result.differences
                }
                
                if result.status == "OK":
                    report["summary"]["ok"] += 1
                    instance_report["resources"]["ok"].append(resource_info)
                elif result.status == "MISSING":
                    report["summary"]["missing"] += 1
                    instance_report["resources"]["missing"].append(resource_info)
                else:
                    report["summary"]["config_diff"] += 1
                    instance_report["resources"]["config_diff"].append(resource_info)
            
            report["instances"].append(instance_report)
        
        return report

    def print_summary(self):
        """Print validation summary."""
        report = self.generate_report()
        
        print("\n" + "="*80)
        print("CONNECT RESOURCES VALIDATION SUMMARY")
        print("="*80)
        print(f"\nGenerated: {report['generated_at']}")
        print(f"\nTotal Instances: {report['summary']['total_instances']}")
        print(f"Total Resources Checked: {report['summary']['total_resources']}")
        print(f"  ✓ OK: {report['summary']['ok']}")
        print(f"  ✗ Missing: {report['summary']['missing']}")
        print(f"  ⚠ Config Differences: {report['summary']['config_diff']}")
        
        for inst in report["instances"]:
            if inst["resources"]["missing"] or inst["resources"]["config_diff"]:
                print(f"\n--- Instance: {inst['alias']} ---")
                
                if inst["resources"]["missing"]:
                    print("\n  MISSING RESOURCES:")
                    for res in inst["resources"]["missing"]:
                        print(f"    - [{res['type']}] {res['name']}")
                
                if inst["resources"]["config_diff"]:
                    print("\n  RESOURCES WITH DIFFERENCES:")
                    for res in inst["resources"]["config_diff"]:
                        print(f"    - [{res['type']}] {res['name']}")
                        for diff in res["differences"][:5]:  # Show first 5 diffs
                            print(f"        • {diff}")
        
        return report


def parse_instance_arns(arns_str: str) -> Dict[str, str]:
    """Parse instance ARNs from string format: alias1=arn1,alias2=arn2"""
    instance_arns = {}
    if arns_str:
        for pair in arns_str.split(','):
            pair = pair.strip()
            if '=' in pair:
                alias, arn = pair.split('=', 1)
                instance_arns[alias.strip()] = arn.strip()
            else:
                print(f"[WARNING] Invalid instance ARN format: {pair}. Expected format: alias=arn")
    return instance_arns


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Validate AWS Connect resources against local definitions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Validate with instance ARNs
  python validate_connect_resources.py --instance-arn "ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123"
  
  # Validate multiple instances
  python validate_connect_resources.py --instance-arn "ocio-aws-test=arn:...,oft-aws-test=arn:..."
  
  # Validate without ARNs (will try to discover by alias)
  python validate_connect_resources.py
        """
    )
    parser.add_argument(
        "--instance-arn",
        type=str,
        help="Instance ARN mapping in format: alias1=arn1,alias2=arn2 (e.g., 'ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123')"
    )
    parser.add_argument(
        "--region",
        type=str,
        default="us-east-1",
        help="AWS region (default: us-east-1)"
    )
    parser.add_argument(
        "--aws-profile",
        type=str,
        help="AWS profile to use for CLI commands"
    )
    parser.add_argument(
        "--account-id",
        type=str,
        help="AWS account ID (for validation/display purposes)"
    )
    parser.add_argument(
        "--resources-path",
        type=str,
        help="Path to resources directory (default: ../resources)"
    )
    
    args = parser.parse_args()
    
    # Get resources path
    script_dir = Path(__file__).parent
    if args.resources_path:
        resources_path = Path(args.resources_path)
    else:
        resources_path = script_dir.parent / "resources"
    
    if not resources_path.exists():
        print(f"[ERROR] Resources path not found: {resources_path}")
        sys.exit(1)
    
    # Parse instance ARNs
    instance_arns = parse_instance_arns(args.instance_arn) if args.instance_arn else {}
    
    print("="*80)
    print("AWS CONNECT RESOURCES VALIDATION")
    print("="*80)
    print(f"\nResources Path: {resources_path}")
    print(f"Region: {args.region}")
    if args.aws_profile:
        print(f"AWS Profile: {args.aws_profile}")
    if args.account_id:
        print(f"Account ID: {args.account_id}")
    if instance_arns:
        print(f"Instance ARNs provided: {len(instance_arns)}")
        for alias, arn in instance_arns.items():
            print(f"  {alias}: {arn}")
    else:
        print("No instance ARNs provided - will attempt to discover by alias")
    
    validator = ConnectResourceValidator(
        str(resources_path),
        region=args.region,
        instance_arns=instance_arns,
        aws_profile=args.aws_profile,
        account_id=args.account_id
    )
    validator.validate_all()
    report = validator.print_summary()
    
    # Save report to file
    report_path = script_dir / "connect_validation_report.json"
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\n\nDetailed report saved to: {report_path}")


if __name__ == "__main__":
    main()

