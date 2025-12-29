"""Resource discovery utilities for lambdas, lexbots, and connect resources."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# Get the resources directory path relative to this file
_INFRA_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_INFRA_ROOT)
RESOURCES_DIR = os.path.join(_REPO_ROOT, "resources")


def _load_json(path: str) -> Dict[str, Any]:
    """Load a JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# =============================================================================
# ARN-to-SSM Mappings
# =============================================================================
def load_arn_ssm_mappings() -> Dict[str, str]:
    """Load ARN to SSM parameter mappings from resources/arn_ssm_mappings.json."""
    mappings_path = os.path.join(RESOURCES_DIR, "arn_ssm_mappings.json")
    if not os.path.isfile(mappings_path):
        return {}
    try:
        data = _load_json(mappings_path)
        return data.get("arn_to_ssm_parameter", {})
    except Exception:
        return {}


def convert_arn_ssm_mappings_to_target(
    project: str,
    environment_name: str,
    source_mappings: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """
    Convert ARN->SSM mappings from source format to target project/environment format.
    
    Source format: /connect/{source-instance}/contact_flows/{FlowName}/arn
    Target format: /connect/{project}/{environment}/flow/{flow-name}/arn
    
    Args:
        project: Target project name
        environment_name: Target environment name
        source_mappings: Optional pre-loaded mappings, loads from file if not provided
    
    Returns:
        Dict mapping ARNs to converted SSM parameter paths
    """
    if source_mappings is None:
        source_mappings = load_arn_ssm_mappings()
    
    converted: Dict[str, str] = {}
    
    for arn, source_ssm_path in source_mappings.items():
        if not arn.startswith("arn:aws:"):
            continue
        
        # Extract resource type and name from source path
        path_parts = source_ssm_path.strip("/").split("/")
        if len(path_parts) < 4:
            continue
        
        # Path format: connect/{instance}/{resource_type}/{name}/...
        resource_type = path_parts[2] if len(path_parts) > 2 else ""
        resource_name = path_parts[3] if len(path_parts) > 3 else ""
        
        if not resource_name:
            continue
        
        # Normalize resource name for target SSM path
        safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", resource_name).lower()
        
        # Map resource types to target path format
        if resource_type == "contact_flows":
            target_path = f"/connect/{project}/{environment_name}/flow/{safe_name}/arn"
        elif resource_type == "contact_flow_modules":
            target_path = f"/connect/{project}/{environment_name}/module/{safe_name}/arn"
        elif resource_type == "lambdas":
            target_path = f"/connect/{project}/{environment_name}/lambda/{safe_name}/arn"
        elif resource_type == "lex":
            # Lex paths: /connect/{instance}/lex/{BotName}/aliases/{alias}/arn
            # Keep original bot name case since that's what LexBotsStack uses
            alias_name = path_parts[5] if len(path_parts) > 5 else "dev"
            target_path = f"/connect/{project}/{environment_name}/lex/{resource_name}/aliases/{alias_name}/arn"
        elif resource_type == "queues":
            target_path = f"/connect/{project}/{environment_name}/queue/{safe_name}/arn"
        elif resource_type == "hours":
            target_path = f"/connect/{project}/{environment_name}/hours/{safe_name}/arn"
        elif resource_type == "bedrock" or "bedrock" in source_ssm_path:
            # Bedrock paths - convert to target format or keep as-is if already in target format
            # Check if this is already a target-format path (contains project/env pattern)
            if f"/{project}/" in source_ssm_path or f"/{environment_name}/" in source_ssm_path:
                # Already in target format - use as-is
                target_path = source_ssm_path
            else:
                # Source format: /connect/{instance}/bedrock/knowledge-bases/{kb_id}/arn
                # Target format: /connect/{project}/{env}/bedrock/kb/{kb_id}/arn
                kb_id = path_parts[-2] if len(path_parts) >= 2 else "default"
                target_path = f"/connect/{project}/{environment_name}/bedrock/kb/{kb_id}/arn"
        elif resource_type == "dynamodb" or "dynamodb" in source_ssm_path:
            # DynamoDB tables - keep as-is since they're external
            target_path = source_ssm_path
        elif resource_type == "views" or "views" in source_ssm_path:
            # Views paths - convert to target format
            view_name = path_parts[-2] if len(path_parts) >= 2 else safe_name
            safe_view_name = re.sub(r"[^a-zA-Z0-9-]", "-", view_name).lower()
            target_path = f"/connect/{project}/{environment_name}/views/{safe_view_name}/arn"
        else:
            # Unknown type - use generic format
            target_path = f"/connect/{project}/{environment_name}/{resource_type}/{safe_name}/arn"
        
        converted[arn] = target_path
    
    return converted


def load_lex_code_hook_mappings() -> Dict[str, Any]:
    """Load Lex code hook mappings from resources/lex_code_hook_mappings.json."""
    mappings_path = os.path.join(RESOURCES_DIR, "lex_code_hook_mappings.json")
    if not os.path.isfile(mappings_path):
        return {}
    try:
        return _load_json(mappings_path)
    except Exception:
        return {}


def load_flow_module_lex_bedrock_mappings() -> Dict[str, Any]:
    """
    Load flow/module/lex/bedrock mappings from resources/flow_module_lex_bedrock_mappings.json.
    
    This file contains comprehensive mappings between:
    - Connect flows and the Lex bots they reference
    - Connect modules and their dependencies
    - Lex bots and their Bedrock KB configurations
    """
    mappings_path = os.path.join(RESOURCES_DIR, "flow_module_lex_bedrock_mappings.json")
    if not os.path.isfile(mappings_path):
        return {}
    try:
        return _load_json(mappings_path)
    except Exception:
        return {}


def get_lex_bot_ssm_from_arn_mappings(bot_folder_name: str) -> Optional[str]:
    """
    Look up the SSM parameter path for a Lex bot from arn_ssm_mappings.json.
    
    Args:
        bot_folder_name: The folder name of the bot in resources/lexbots
        
    Returns:
        The SSM parameter path if found, None otherwise
    """
    arn_mappings = load_arn_ssm_mappings()
    
    for arn, ssm_path in arn_mappings.items():
        if "lex:" not in arn.lower():
            continue
        # Check if the SSM path contains the bot folder name
        if bot_folder_name.lower() in ssm_path.lower():
            return ssm_path
    
    return None


def get_bedrock_kb_ssm_from_arn_mappings(kb_arn: str) -> Optional[str]:
    """
    Look up the SSM parameter path for a Bedrock KB from arn_ssm_mappings.json.
    
    Args:
        kb_arn: The Bedrock Knowledge Base ARN
        
    Returns:
        The SSM parameter path if found, None otherwise
    """
    arn_mappings = load_arn_ssm_mappings()
    return arn_mappings.get(kb_arn)


# =============================================================================
# Lambda Discovery
# =============================================================================
@dataclass(frozen=True)
class LambdaDefinition:
    """Represents a Lambda function discovered from resources/lambdas."""
    name: str
    function_name: str
    runtime: str
    handler: str
    timeout: int
    memory_size: int
    vpc_enabled: bool
    source_path: str
    role_logical_name: str = ""


def discover_lambdas() -> List[LambdaDefinition]:
    """
    Discover all Lambda functions in resources/lambdas.
    Each subfolder should contain function.json with metadata and src/ with code.
    """
    lambdas_dir = os.path.join(RESOURCES_DIR, "lambdas")
    if not os.path.isdir(lambdas_dir):
        return []
    
    result = []
    for entry in os.listdir(lambdas_dir):
        entry_path = os.path.join(lambdas_dir, entry)
        if not os.path.isdir(entry_path):
            continue
        
        func_json = os.path.join(entry_path, "function.json")
        src_path = os.path.join(entry_path, "src")
        
        if not os.path.isfile(func_json):
            continue
        
        try:
            config = _load_json(func_json)
            runtime = config.get("runtime", "python3.11")
            # Normalize runtime to supported version
            if runtime.startswith("python3.14") or runtime.startswith("python3.13"):
                runtime = "python3.12"
            elif runtime.startswith("python3.12"):
                runtime = "python3.12"
            elif runtime.startswith("python3.11"):
                runtime = "python3.11"
            else:
                runtime = "python3.11"
            
            result.append(LambdaDefinition(
                name=entry,
                function_name=config.get("functionName", entry),
                runtime=runtime,
                handler=config.get("handler", "lambda_function.lambda_handler"),
                timeout=min(config.get("timeout", 30), 900),  # Cap at 15 minutes
                memory_size=config.get("memorySize", 128),
                vpc_enabled=config.get("vpcEnabled", False),
                source_path=src_path if os.path.isdir(src_path) else entry_path,
                role_logical_name=config.get("roleLogicalName", ""),
            ))
        except Exception:
            continue
    
    return result


def get_lambda_ssm_param_name(lambda_name: str, project: str, environment: str) -> str:
    """Get the SSM parameter name for a lambda function."""
    # Normalize the name - strip common prefixes
    base_name = lambda_name
    for prefix in [f"{project}-{environment}-", "dc-ocfo-", "ocfo-", "ocio-"]:
        if base_name.startswith(prefix):
            base_name = base_name[len(prefix):]
            break
    
    return f"/connect/{project}/{environment}/lambda/{base_name}/arn"


# =============================================================================
# Lex Bot Discovery
# =============================================================================
@dataclass
class LexBotDefinition:
    """Represents a Lex bot discovered from resources/lexbots."""
    name: str
    folder_name: str
    bot_path: str
    deploy_json_path: str
    bot_id: str = ""  # From Bot.json "identifier" field
    alias_name: str = "dev"  # From deploy.json "aliasName" field
    role_logical_name: str = ""  # From deploy.json "roleLogicalName" field
    locales: List[str] = field(default_factory=list)
    aliases: List[str] = field(default_factory=list)
    intents_with_bedrock_kb: Dict[str, str] = field(default_factory=dict)  # intent -> kb_arn
    intents_with_code_hooks: Dict[str, str] = field(default_factory=dict)  # intent -> lambda_arn


def discover_lexbots() -> List[LexBotDefinition]:
    """
    Discover all Lex bots in resources/lexbots.
    Each subfolder should contain deploy.json and expanded/ with bot definition.
    """
    lexbots_dir = os.path.join(RESOURCES_DIR, "lexbots")
    if not os.path.isdir(lexbots_dir):
        return []
    
    result = []
    for entry in os.listdir(lexbots_dir):
        entry_path = os.path.join(lexbots_dir, entry)
        if not os.path.isdir(entry_path):
            continue
        
        # Skip special folders
        if entry in ("iam_roles",):
            continue
        
        deploy_json_path = os.path.join(entry_path, "deploy.json")
        expanded_path = os.path.join(entry_path, "expanded")
        bot_json = os.path.join(expanded_path, "Bot.json")
        
        if not os.path.isfile(bot_json):
            continue
        
        try:
            bot_config = _load_json(bot_json)
            bot_name = bot_config.get("name", bot_config.get("botName", entry))
            bot_id = bot_config.get("identifier", "")
            
            # Load deploy.json for alias and role info
            deploy_config: Dict[str, Any] = {}
            if os.path.isfile(deploy_json_path):
                try:
                    deploy_config = _load_json(deploy_json_path)
                except Exception:
                    pass
            
            alias_name = deploy_config.get("aliasName", "dev")
            role_logical_name = deploy_config.get("roleLogicalName", "")
            
            # Discover locales
            locales = []
            locales_path = os.path.join(expanded_path, "BotLocales")
            if os.path.isdir(locales_path):
                locales = [l for l in os.listdir(locales_path) if os.path.isdir(os.path.join(locales_path, l))]
            
            # Discover Bedrock KB references and Lambda code hooks
            bedrock_refs = {}
            code_hooks = {}
            for locale in locales:
                intents_path = os.path.join(locales_path, locale, "Intents")
                if not os.path.isdir(intents_path):
                    continue
                for intent_name in os.listdir(intents_path):
                    intent_json = os.path.join(intents_path, intent_name, "Intent.json")
                    if os.path.isfile(intent_json):
                        try:
                            intent_data = _load_json(intent_json)
                            # Check for Bedrock KB in qnAIntentConfiguration
                            qna_config = intent_data.get("qnAIntentConfiguration", {})
                            if qna_config:
                                ds_config = qna_config.get("dataSourceConfiguration", {})
                                if ds_config:
                                    kb_config = ds_config.get("bedrockKnowledgeStoreConfiguration", {})
                                    if kb_config:
                                        kb_arn = kb_config.get("bedrockKnowledgeBaseArn")
                                        if kb_arn:
                                            bedrock_refs[intent_name] = kb_arn
                            
                            # Check for fulfillment code hook
                            fulfillment_hook = intent_data.get("fulfillmentCodeHook", {})
                            if fulfillment_hook and fulfillment_hook.get("isActive"):
                                code_hooks[intent_name] = "fulfillment"
                            
                            # Check for dialog code hook
                            dialog_hook = intent_data.get("dialogCodeHook", {})
                            if dialog_hook and dialog_hook.get("enabled"):
                                code_hooks[intent_name] = code_hooks.get(intent_name, "") + ",dialog"
                        except Exception:
                            pass
            
            result.append(LexBotDefinition(
                name=bot_name,
                folder_name=entry,
                bot_path=expanded_path,
                deploy_json_path=deploy_json_path if os.path.isfile(deploy_json_path) else "",
                bot_id=bot_id,
                alias_name=alias_name,
                role_logical_name=role_logical_name,
                locales=locales,
                intents_with_bedrock_kb=bedrock_refs,
                intents_with_code_hooks=code_hooks,
            ))
        except Exception:
            continue
    
    return result


def get_lex_ssm_param_name(bot_name: str, alias_name: str, project: str, environment: str) -> str:
    """Get the SSM parameter name for a Lex bot alias."""
    # Normalize bot name for SSM path
    safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", bot_name).lower()
    return f"/connect/{project}/{environment}/lex/{safe_name}/aliases/{alias_name}/arn"


# =============================================================================
# Bedrock Knowledge Base Discovery
# =============================================================================
def discover_bedrock_kb_arns() -> Dict[str, str]:
    """
    Discover Bedrock KB ARNs used in Lex bots and return SSM param name suggestions.
    Returns dict: {kb_arn: suggested_ssm_param_name}
    """
    kb_arns = {}
    
    # Check arn_ssm_mappings.json first
    arn_mappings = load_arn_ssm_mappings()
    for arn, ssm_path in arn_mappings.items():
        if "bedrock" in arn.lower() and "knowledge-base" in arn.lower():
            kb_arns[arn] = ssm_path
    
    # Also scan lexbots for any KB ARNs not in mappings
    bots = discover_lexbots()
    for bot in bots:
        for intent_name, kb_arn in bot.intents_with_bedrock_kb.items():
            if kb_arn not in kb_arns:
                # Suggest SSM param name based on KB ID
                kb_id = kb_arn.split("/")[-1] if "/" in kb_arn else kb_arn
                kb_arns[kb_arn] = f"/bedrock/knowledge-base/{kb_id}/arn"
    
    return kb_arns


# =============================================================================
# Connect Instance Discovery
# =============================================================================
@dataclass
class ConnectInstanceDefinition:
    """Represents a Connect instance discovered from resources/connect/instances."""
    folder_name: str
    instance_alias: str
    instance_arn: str
    region: str
    flows_path: str
    modules_path: str
    hours_path: str
    queues_path: str
    prompts_path: str


def discover_connect_instances() -> List[ConnectInstanceDefinition]:
    """
    Discover all Connect instances in resources/connect/instances.
    Each subfolder represents an instance with flows/, modules/, hours/, etc.
    """
    instances_dir = os.path.join(RESOURCES_DIR, "connect", "instances")
    if not os.path.isdir(instances_dir):
        return []
    
    result = []
    for entry in os.listdir(instances_dir):
        entry_path = os.path.join(instances_dir, entry)
        if not os.path.isdir(entry_path):
            continue
        
        manifest_path = os.path.join(entry_path, "manifest.json")
        if os.path.isfile(manifest_path):
            try:
                manifest = _load_json(manifest_path)
                source = manifest.get("source", {})
                instance_info = source.get("connectInstance", {})
                
                result.append(ConnectInstanceDefinition(
                    folder_name=entry,
                    instance_alias=instance_info.get("instanceAlias", entry),
                    instance_arn=instance_info.get("instanceArn", ""),
                    region=instance_info.get("region", "us-east-1"),
                    flows_path=os.path.join(entry_path, "flows"),
                    modules_path=os.path.join(entry_path, "modules"),
                    hours_path=os.path.join(entry_path, "hours"),
                    queues_path=os.path.join(entry_path, "queues"),
                    prompts_path=os.path.join(entry_path, "prompts"),
                ))
            except Exception:
                # Fallback without manifest
                result.append(ConnectInstanceDefinition(
                    folder_name=entry,
                    instance_alias=entry,
                    instance_arn="",
                    region="us-east-1",
                    flows_path=os.path.join(entry_path, "flows"),
                    modules_path=os.path.join(entry_path, "modules"),
                    hours_path=os.path.join(entry_path, "hours"),
                    queues_path=os.path.join(entry_path, "queues"),
                    prompts_path=os.path.join(entry_path, "prompts"),
                ))
        else:
            result.append(ConnectInstanceDefinition(
                folder_name=entry,
                instance_alias=entry,
                instance_arn="",
                region="us-east-1",
                flows_path=os.path.join(entry_path, "flows"),
                modules_path=os.path.join(entry_path, "modules"),
                hours_path=os.path.join(entry_path, "hours"),
                queues_path=os.path.join(entry_path, "queues"),
                prompts_path=os.path.join(entry_path, "prompts"),
            ))
    
    return result


def get_instance_folder_for_environment(domain: str, environment_name: str) -> str:
    """
    Get the instance folder name for a given domain and environment.
    Maps: ocio-aws-test -> ocio-aws-dev (if environment is dev)
    """
    # Pattern: {domain}-aws-{env}
    # test -> dev, prod -> prod, etc.
    env_suffix = environment_name.lower()
    if env_suffix == "dev":
        return f"{domain}-aws-test"
    return f"{domain}-aws-{env_suffix}"


def load_connect_resource(resource_path: str) -> Dict[str, Any]:
    """Load a Connect resource JSON file (flow, module, hours, queue, etc.)."""
    if not os.path.isfile(resource_path):
        return {}
    return _load_json(resource_path)


def discover_connect_flows(instance: ConnectInstanceDefinition) -> List[Dict[str, Any]]:
    """Discover all flows for a Connect instance."""
    if not os.path.isdir(instance.flows_path):
        return []
    
    flows = []
    for fname in os.listdir(instance.flows_path):
        if not fname.lower().endswith(".json"):
            continue
        flow_path = os.path.join(instance.flows_path, fname)
        try:
            flow_data = _load_json(flow_path)
            flow_data["_source_file"] = fname
            flow_data["_source_path"] = flow_path
            flows.append(flow_data)
        except Exception:
            continue
    return flows


def discover_connect_modules(instance: ConnectInstanceDefinition) -> List[Dict[str, Any]]:
    """Discover all modules for a Connect instance."""
    if not os.path.isdir(instance.modules_path):
        return []
    
    modules = []
    for fname in os.listdir(instance.modules_path):
        if not fname.lower().endswith(".json"):
            continue
        module_path = os.path.join(instance.modules_path, fname)
        try:
            module_data = _load_json(module_path)
            module_data["_source_file"] = fname
            module_data["_source_path"] = module_path
            modules.append(module_data)
        except Exception:
            continue
    return modules


def discover_connect_hours(instance: ConnectInstanceDefinition) -> List[Dict[str, Any]]:
    """Discover all hours of operation for a Connect instance."""
    if not os.path.isdir(instance.hours_path):
        return []
    
    hours = []
    for fname in os.listdir(instance.hours_path):
        if not fname.lower().endswith(".json"):
            continue
        hours_path = os.path.join(instance.hours_path, fname)
        try:
            hours_data = _load_json(hours_path)
            hours_data["_source_file"] = fname
            hours_data["_source_path"] = hours_path
            hours.append(hours_data)
        except Exception:
            continue
    return hours


def discover_connect_queues(instance: ConnectInstanceDefinition) -> List[Dict[str, Any]]:
    """Discover all queues for a Connect instance."""
    if not os.path.isdir(instance.queues_path):
        return []
    
    queues = []
    for fname in os.listdir(instance.queues_path):
        if not fname.lower().endswith(".json"):
            continue
        queue_path = os.path.join(instance.queues_path, fname)
        try:
            queue_data = _load_json(queue_path)
            queue_data["_source_file"] = fname
            queue_data["_source_path"] = queue_path
            queues.append(queue_data)
        except Exception:
            continue
    return queues


def discover_connect_routing_profiles(instance: ConnectInstanceDefinition) -> List[Dict[str, Any]]:
    """Discover all routing profiles for a Connect instance."""
    routing_profiles_path = os.path.join(
        os.path.dirname(instance.queues_path), "routing_profiles"
    )
    if not os.path.isdir(routing_profiles_path):
        return []
    
    profiles = []
    for fname in os.listdir(routing_profiles_path):
        if not fname.lower().endswith(".json"):
            continue
        profile_path = os.path.join(routing_profiles_path, fname)
        try:
            profile_data = _load_json(profile_path)
            profile_data["_source_file"] = fname
            profile_data["_source_path"] = profile_path
            profiles.append(profile_data)
        except Exception:
            continue
    return profiles
