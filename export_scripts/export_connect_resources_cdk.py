#!/usr/bin/env python3
"""Export Amazon Connect resources in CDK-compatible format.

This script exports Connect resources (hours, prompts, queues, routing profiles,
modules, flows) in a format that can be used by CDK to recreate them deterministically
in another account/environment, with placeholders resolved at deploy time.

Export contract:
- Uses logical names (not IDs) for filenames
- Replaces IDs/ARNs with placeholder references
- Creates manifest.json with deploy order
- Tracks dependencies for validation
- Validates Connect flow rules
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse
from dataclasses import dataclass, field, asdict

import boto3
from botocore.exceptions import BotoCoreError, ClientError


# Known default/built-in resource names that ship with a fresh Connect instance
DEFAULT_CONTACT_FLOW_NAMES = {
    "sample inbound flow",
    "sample outbound flow",
    "sample queue configurations",
    "sample customer queue flow",
    "sample customer whisper flow",
    "sample agent whisper flow",
    "sample disconnect flow",
    "sample hold flow",
    "sample transfer to agent",
    "sample transfer to queue",
    "default customer queue",
}

DEFAULT_CONTACT_FLOW_MODULE_NAMES: set[str] = set()

DEFAULT_QUEUE_NAMES = {
    "basicqueue",
}

DEFAULT_HOURS_OF_OPERATION_NAMES = {
    "basichours",
    "basic hours",
}

DEFAULT_PROMPT_NAMES = {
    "default customer queue",
    "default agent hold",
    "default customer hold",
    "default customer whisper",
    "default agent whisper",
}

DEFAULT_ROUTING_PROFILE_NAMES: set[str] = set()


@dataclass
class ResourceMapping:
    """Maps source IDs to logical names for reference replacement."""
    source_id: str
    logical_name: str
    resource_type: str


@dataclass
class DependencySet:
    """Tracks dependencies for a flow/module."""
    queues: List[str] = field(default_factory=list)
    prompts: List[str] = field(default_factory=list)
    modules: List[str] = field(default_factory=list)
    lex_bots: List[Dict[str, str]] = field(default_factory=list)
    lambdas: List[str] = field(default_factory=list)
    hours: List[str] = field(default_factory=list)


def safe_logical_name(name: str) -> str:
    """Convert a resource name to a safe logical name for CDK."""
    if not name:
        return "Unnamed"
    # Remove special characters, keep alphanumeric, spaces, hyphens, underscores
    cleaned = re.sub(r"[^A-Za-z0-9\s_\-]", "", name)
    # Replace spaces with underscores
    cleaned = re.sub(r"\s+", "_", cleaned)
    # Remove leading/trailing underscores
    cleaned = cleaned.strip("_")
    # Ensure it starts with a letter
    if cleaned and not cleaned[0].isalpha():
        cleaned = f"Resource_{cleaned}"
    return cleaned or "Unnamed"


def is_default_resource(resource_type: str, name: str) -> bool:
    """Return True if the resource name is considered a built-in default."""
    if not name:
        return False

    n = name.strip().lower()

    # Global rule: anything whose name starts with "Sample " or "Default " is treated as default
    if n.startswith("sample ") or n.startswith("default "):
        return True

    type_map = {
        "contact_flow": DEFAULT_CONTACT_FLOW_NAMES,
        "contact_flow_module": DEFAULT_CONTACT_FLOW_MODULE_NAMES,
        "queue": DEFAULT_QUEUE_NAMES,
        "hours_of_operation": DEFAULT_HOURS_OF_OPERATION_NAMES,
        "prompt": DEFAULT_PROMPT_NAMES,
        "routing_profile": DEFAULT_ROUTING_PROFILE_NAMES,
    }

    return n in type_map.get(resource_type, set())


def get_connect_client(profile: str, region: str):
    """Create a boto3 Amazon Connect client."""
    session = boto3.Session(profile_name=profile, region_name=region)
    return session.client("connect")


def paginate(method, result_key: str, **kwargs) -> List[Dict[str, Any]]:
    """Generic paginator helper for AWS Connect list_* APIs."""
    items: List[Dict[str, Any]] = []
    next_token: str | None = None

    while True:
        call_args = dict(kwargs)
        if next_token:
            call_args["NextToken"] = next_token
        response = method(**call_args)
        items.extend(response.get(result_key, []))
        next_token = response.get("NextToken")
        if not next_token:
            break

    return items


def list_instances(connect_client) -> List[Dict[str, Any]]:
    """Return all Amazon Connect instances in the current region/account."""
    return paginate(connect_client.list_instances, "InstanceSummaryList")


def extract_lambda_name_from_arn(arn: str) -> Optional[str]:
    """Extract Lambda function name from ARN."""
    # Format: arn:aws:lambda:region:account:function:name
    parts = arn.split(":")
    if len(parts) >= 7 and parts[2] == "lambda" and parts[5] == "function":
        return parts[6].split(":")[0]  # Handle version/alias
    return None


def extract_lex_bot_info_from_arn(arn: str) -> Optional[Tuple[str, str]]:
    """Extract Lex bot name and alias from ARN.
    
    Returns: (bot_name, alias) or None
    """
    # Format: arn:aws:lex:region:account:bot-alias/bot_id/alias_id
    # We need to map bot_id to bot_name - this will be done during processing
    match = re.search(r"bot-alias/([A-Z0-9]+)/([A-Z0-9]+)", arn)
    if match:
        bot_id = match.group(1)
        alias_id = match.group(2)
        # Return placeholder - will be resolved later with actual bot name
        return (bot_id, alias_id)
    return None


class ConnectResourceExporter:
    """Exports Connect resources in CDK-compatible format."""
    
    def __init__(
        self,
        connect_client,
        instance: Dict[str, Any],
        base_output_dir: Path,
        region: str,
        lex_bot_mapping: Optional[Dict[str, str]] = None,
        lex_alias_mapping: Optional[Dict[Tuple[str, str], str]] = None,
        lex_bot_export_dir: Optional[Path] = None,
    ):
        self.connect_client = connect_client
        self.instance = instance
        self.instance_id = instance["Id"]
        self.instance_arn = instance.get("Arn", "")
        self.instance_alias = instance.get("InstanceAlias") or self.instance_id
        self.region = region
        self.lex_bot_mapping = lex_bot_mapping or {}  # bot_id -> bot_name
        self.lex_bot_alias_mapping: Dict[Tuple[str, str], str] = lex_alias_mapping or {}  # (bot_id, alias_id) -> alias_name
        self.lex_bot_export_dir = lex_bot_export_dir
        
        # Create instance-specific output directory
        instance_dir_name = safe_logical_name(self.instance_alias)
        self.output_dir = base_output_dir / "instances" / instance_dir_name
        
        # Resource mappings: source_id -> logical_name
        self.mappings: Dict[str, ResourceMapping] = {}
        
        # Track all exported resources with metadata
        self.exported_resources: Dict[str, List[str]] = {
            "hours": [],
            "prompts": [],
            "queues": [],
            "routing_profiles": [],
            "modules": [],
            "flows": [],
        }
        
        # Track resource metadata for inventory
        self.inventory: Dict[str, List[Dict[str, Any]]] = {
            "queues": [],
            "prompts": [],
            "hours": [],
            "modules": [],
            "flows": [],
        }
        
        # Track Lex references found in flows/modules (source ARN -> logical info)
        self.lex_references: Dict[str, Dict[str, Any]] = {}  # source_alias_arn -> {logicalName, aliasName, botId, aliasId}
        
        # Track skipped resources (flows/modules with cross-account Lex references)
        self.skipped_resources: List[Dict[str, Any]] = []  # List of skipped resources with reason
        
        # Create directory structure
        self._create_directories()
    
    def _create_directories(self) -> None:
        """Create the required directory structure."""
        for subdir in ["hours", "prompts", "queues", "routing_profiles", "modules", "flows", "connect_assets/prompts", "raw/flows", "raw/modules"]:
            (self.output_dir / subdir).mkdir(parents=True, exist_ok=True)
    
    def _register_mapping(self, source_id: str, logical_name: str, resource_type: str) -> None:
        """Register a resource mapping."""
        self.mappings[source_id] = ResourceMapping(
            source_id=source_id,
            logical_name=logical_name,
            resource_type=resource_type
        )
    
    def export_hours_of_operation(self) -> None:
        """Export hours of operation."""
        hours_list = paginate(
            self.connect_client.list_hours_of_operations,
            "HoursOfOperationSummaryList",
            InstanceId=self.instance_id,
            MaxResults=100,
        )
        
        for summary in hours_list:
            hoo_id = summary["Id"]
            name = summary.get("Name") or hoo_id
            
            if is_default_resource("hours_of_operation", name):
                print(f"  Skipping default hours of operation: {name}")
                continue
            
            logical_name = safe_logical_name(name)
            print(f"  Exporting hours of operation: {name} -> {logical_name}")
            
            try:
                resp = self.connect_client.describe_hours_of_operation(
                    InstanceId=self.instance_id,
                    HoursOfOperationId=hoo_id,
                )
                data = resp.get("HoursOfOperation", {})
            except (ClientError, BotoCoreError) as e:
                print(f"    ERROR: Failed to describe hours: {e}")
                continue
            
            # Build export format
            config = []
            for day_config in data.get("Config", []):
                day = day_config.get("Day")
                start_time = day_config.get("StartTime", {})
                end_time = day_config.get("EndTime", {})
                
                config.append({
                    "day": day,
                    "startTime": {
                        "hours": start_time.get("Hours", 0),
                        "minutes": start_time.get("Minutes", 0),
                    },
                    "endTime": {
                        "hours": end_time.get("Hours", 0),
                        "minutes": end_time.get("Minutes", 0),
                    },
                })
            
            export_data = {
                "logicalName": logical_name,
                "name": name,
                "description": data.get("Description", ""),
                "timeZone": data.get("TimeZone", "America/New_York"),
                "config": config,
                "tags": data.get("Tags", {}),
            }
            
            # Register mapping
            self._register_mapping(hoo_id, logical_name, "hours_of_operation")
            
            # Add to inventory
            self.inventory["hours"].append({
                "logicalName": logical_name,
                "name": name,
            })
            
            # Write file
            file_path = self.output_dir / "hours" / f"{logical_name}.json"
            with file_path.open("w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2)
            
            self.exported_resources["hours"].append(logical_name)
    
    def export_prompts(self) -> None:
        """Export prompts with audio file handling."""
        prompts = paginate(
            self.connect_client.list_prompts,
            "PromptSummaryList",
            InstanceId=self.instance_id,
            MaxResults=100,
        )
        
        for summary in prompts:
            prompt_id = summary["Id"]
            name = summary.get("Name") or prompt_id
            
            if is_default_resource("prompt", name):
                print(f"  Skipping default prompt: {name}")
                continue
            
            logical_name = safe_logical_name(name)
            print(f"  Exporting prompt: {name} -> {logical_name}")
            
            try:
                resp = self.connect_client.describe_prompt(
                    InstanceId=self.instance_id,
                    PromptId=prompt_id,
                )
                data = resp.get("Prompt", {})
            except (ClientError, BotoCoreError) as e:
                print(f"    ERROR: Failed to describe prompt: {e}")
                continue
            
            # Get prompt content (audio file)
            content_type = data.get("PromptType", "AUDIO")
            file_path_relative = None
            
            if content_type == "AUDIO":
                # Try to get the audio file URL
                try:
                    # Get prompt content URL
                    content_resp = self.connect_client.get_prompt_file(
                        InstanceId=self.instance_id,
                        PromptId=prompt_id,
                    )
                    file_url = content_resp.get("PromptPresignedUrl")
                    
                    if file_url:
                        # Download the file
                        import urllib.request
                        # Try to preserve original extension if available
                        # Default to .wav
                        audio_filename = f"{logical_name}.wav"
                        audio_path = self.output_dir / "connect_assets" / "prompts" / audio_filename
                        audio_path.parent.mkdir(parents=True, exist_ok=True)
                        
                        urllib.request.urlretrieve(file_url, audio_path)
                        file_path_relative = f"connect_assets/prompts/{audio_filename}"
                        print(f"    Downloaded audio file: {audio_filename}")
                    else:
                        print(f"    WARNING: No presigned URL available for prompt audio")
                except ClientError as e:
                    error_code = e.response.get("Error", {}).get("Code", "")
                    if error_code == "ResourceNotFoundException":
                        print(f"    WARNING: Prompt file not found (may be text-to-speech)")
                    else:
                        print(f"    WARNING: Could not download prompt audio: {e}")
                except Exception as e:
                    print(f"    WARNING: Could not download prompt audio: {e}")
                    # Continue without audio file
            
            export_data = {
                "logicalName": logical_name,
                "name": name,
                "description": data.get("Description", ""),
                "contentType": "audio/wav" if content_type == "AUDIO" else "text/plain",
            }
            
            if file_path_relative:
                export_data["file"] = file_path_relative
            
            export_data["tags"] = data.get("Tags", {})
            
            # Register mapping
            self._register_mapping(prompt_id, logical_name, "prompt")
            
            # Add to inventory
            self.inventory["prompts"].append({
                "logicalName": logical_name,
                "name": name,
            })
            
            # Write file
            file_path = self.output_dir / "prompts" / f"{logical_name}.json"
            with file_path.open("w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2)
            
            self.exported_resources["prompts"].append(logical_name)
    
    def export_queues(self) -> None:
        """Export queues with reference replacement."""
        queues = paginate(
            self.connect_client.list_queues,
            "QueueSummaryList",
            InstanceId=self.instance_id,
            MaxResults=100,
        )
        
        for summary in queues:
            queue_id = summary["Id"]
            name = summary.get("Name") or queue_id
            
            if is_default_resource("queue", name):
                print(f"  Skipping default queue: {name}")
                continue
            
            logical_name = safe_logical_name(name)
            print(f"  Exporting queue: {name} -> {logical_name}")
            
            try:
                resp = self.connect_client.describe_queue(
                    InstanceId=self.instance_id,
                    QueueId=queue_id,
                )
                data = resp.get("Queue", {})
            except ClientError as e:
                error_code = e.response.get("Error", {}).get("Code", "")
                if error_code == "ResourceNotFoundException":
                    print(f"    WARNING: Queue not found (may have been deleted): {name} ({queue_id})")
                    # Track as skipped resource
                    self.skipped_resources.append({
                        "resourceType": "queue",
                        "name": name,
                        "id": queue_id,
                        "reason": f"Queue not found: {error_code}",
                    })
                else:
                    print(f"    ERROR: Failed to describe queue: {e}")
                continue
            except BotoCoreError as e:
                print(f"    ERROR: Failed to describe queue: {e}")
                continue
            
            export_data = {
                "logicalName": logical_name,
                "name": name,
                "description": data.get("Description", ""),
                "maxContacts": data.get("MaxContacts", 0),
            }
            
            # Handle hours of operation reference
            hours_ref = data.get("HoursOfOperationId")
            if hours_ref:
                hours_mapping = self.mappings.get(hours_ref)
                if hours_mapping:
                    export_data["hoursOfOperation"] = {
                        "Ref": "ConnectHoursId",
                        "name": hours_mapping.logical_name,
                    }
                else:
                    print(f"    WARNING: Hours of operation {hours_ref} not found in mappings")
            
            # Handle outbound caller config
            outbound_config = data.get("OutboundCallerConfig", {})
            if outbound_config:
                caller_config = {
                    "outboundCallerIdName": outbound_config.get("OutboundCallerIdName", ""),
                }
                
                # Phone number reference (if managed)
                caller_id_number = outbound_config.get("OutboundCallerIdNumber")
                if caller_id_number:
                    # For now, we'll skip phone number refs as they're often pre-provisioned
                    # This can be extended if phone numbers are managed via CDK
                    pass
                
                # Outbound flow reference
                outbound_flow_id = outbound_config.get("OutboundFlowId")
                if outbound_flow_id:
                    flow_mapping = self.mappings.get(outbound_flow_id)
                    if flow_mapping:
                        caller_config["outboundFlowRef"] = {
                            "Ref": "ConnectFlowId",
                            "name": flow_mapping.logical_name,
                        }
                
                if caller_config:
                    export_data["outboundCallerConfig"] = caller_config
            
            export_data["tags"] = data.get("Tags", {})
            
            # Register mapping
            self._register_mapping(queue_id, logical_name, "queue")
            
            # Add to inventory
            self.inventory["queues"].append({
                "logicalName": logical_name,
                "name": name,
            })
            
            # Write file
            file_path = self.output_dir / "queues" / f"{logical_name}.json"
            with file_path.open("w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2)
            
            self.exported_resources["queues"].append(logical_name)
    
    def export_routing_profiles(self) -> None:
        """Export routing profiles (optional but recommended)."""
        try:
            routing_profiles = paginate(
                self.connect_client.list_routing_profiles,
                "RoutingProfileSummaryList",
                InstanceId=self.instance_id,
                MaxResults=100,
            )
        except Exception as e:
            print(f"  WARNING: Could not list routing profiles: {e}")
            return
        
        for summary in routing_profiles:
            profile_id = summary["Id"]
            name = summary.get("Name") or profile_id
            
            if is_default_resource("routing_profile", name):
                print(f"  Skipping default routing profile: {name}")
                continue
            
            logical_name = safe_logical_name(name)
            print(f"  Exporting routing profile: {name} -> {logical_name}")
            
            try:
                resp = self.connect_client.describe_routing_profile(
                    InstanceId=self.instance_id,
                    RoutingProfileId=profile_id,
                )
                data = resp.get("RoutingProfile", {})
            except (ClientError, BotoCoreError) as e:
                print(f"    ERROR: Failed to describe routing profile: {e}")
                continue
            
            export_data = {
                "logicalName": logical_name,
                "name": name,
                "description": data.get("Description", ""),
            }
            
            # Default outbound queue
            default_queue_id = data.get("DefaultOutboundQueueId")
            if default_queue_id:
                queue_mapping = self.mappings.get(default_queue_id)
                if queue_mapping:
                    export_data["defaultOutboundQueue"] = {
                        "Ref": "ConnectQueueId",
                        "name": queue_mapping.logical_name,
                    }
            
            # Media concurrencies
            media_concurrencies = data.get("MediaConcurrencies", [])
            if media_concurrencies:
                export_data["mediaConcurrencies"] = [
                    {
                        "channel": mc.get("Channel"),
                        "concurrency": mc.get("Concurrency", 1),
                    }
                    for mc in media_concurrencies
                ]
            
            # Queue configs
            queue_configs = data.get("QueueConfigs", [])
            if queue_configs:
                queue_config_list = []
                for qc in queue_configs:
                    queue_id = qc.get("QueueId")
                    if queue_id:
                        queue_mapping = self.mappings.get(queue_id)
                        if queue_mapping:
                            queue_config_list.append({
                                "queue": {
                                    "Ref": "ConnectQueueId",
                                    "name": queue_mapping.logical_name,
                                },
                                "priority": qc.get("Priority", 1),
                                "delay": qc.get("Delay", 0),
                            })
                if queue_config_list:
                    export_data["queueConfigs"] = queue_config_list
            
            export_data["tags"] = data.get("Tags", {})
            
            # Register mapping
            self._register_mapping(profile_id, logical_name, "routing_profile")
            
            # Write file
            file_path = self.output_dir / "routing_profiles" / f"{logical_name}.json"
            with file_path.open("w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2)
            
            self.exported_resources["routing_profiles"].append(logical_name)
    
    def _replace_references_in_content(
        self,
        content: Any,
        dependencies: DependencySet,
    ) -> Tuple[Any, DependencySet]:
        """Replace IDs/ARNs in flow/module content with placeholder references.
        
        This walks the entire JSON tree to find and replace identifiers in:
        - Actions[*].Parameters
        - Actions[*].Transitions
        - Nested JSON blobs inside stringified JSON fields
        """
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except json.JSONDecodeError:
                return content, dependencies
        
        if not isinstance(content, dict):
            return content, dependencies
        
        # Process Metadata section which may contain module references
        metadata = content.get("Metadata", {})
        if isinstance(metadata, dict):
            # Check ActionMetadata for module references
            action_metadata = metadata.get("ActionMetadata", {})
            if isinstance(action_metadata, dict):
                for action_id, action_meta in action_metadata.items():
                    if isinstance(action_meta, dict):
                        meta_params = action_meta.get("parameters", {})
                        if isinstance(meta_params, dict):
                            # Check for FlowModuleId in metadata
                            if "FlowModuleId" in meta_params:
                                module_ref = meta_params["FlowModuleId"]
                                if isinstance(module_ref, dict) and module_ref.get("useDynamic"):
                                    # Dynamic reference - skip
                                    continue
                                elif isinstance(module_ref, str):
                                    # Process module reference
                                    module_id = module_ref
                                    if ":$LATEST" in module_id:
                                        module_id = module_id.split(":$LATEST")[0]
                                    elif module_id.startswith("arn:aws:connect:"):
                                        match = re.search(r'/flow-module/([a-f0-9-]+)', module_id)
                                        if match:
                                            module_id = match.group(1)
                                    
                                    module_mapping = self.mappings.get(module_id)
                                    if module_mapping:
                                        meta_params["FlowModuleId"] = {
                                            "Ref": "ConnectModuleId",
                                            "name": module_mapping.logical_name,
                                        }
                                        if module_mapping.logical_name not in dependencies.modules:
                                            dependencies.modules.append(module_mapping.logical_name)
            
            # Process other metadata sections for ARNs (but avoid infinite recursion)
            # Only process string values that might contain ARNs, not the whole structure
            self._process_metadata_arns(metadata, dependencies)
        
        # Process Actions recursively
        actions = content.get("Actions", [])
        for action in actions:
            # Process transitions (may contain references)
            transitions = action.get("Transitions", {})
            if isinstance(transitions, dict):
                # Transitions can have nested structures with references
                transitions, dependencies = self._process_transitions(transitions, dependencies)
                action["Transitions"] = transitions
            params = action.get("Parameters", {})
            
            # Replace queue IDs (can be ID string or ARN)
            if "QueueId" in params:
                queue_id = params["QueueId"]
                if isinstance(queue_id, str):
                    # Check if it's an ARN
                    if queue_id.startswith("arn:aws:connect:"):
                        # Extract ID from ARN
                        match = re.search(r'/queue/([a-f0-9-]+)', queue_id)
                        if match:
                            queue_id = match.group(1)
                    
                    queue_mapping = self.mappings.get(queue_id)
                    if queue_mapping:
                        params["QueueId"] = {
                            "Ref": "ConnectQueueId",
                            "name": queue_mapping.logical_name,
                        }
                        if queue_mapping.logical_name not in dependencies.queues:
                            dependencies.queues.append(queue_mapping.logical_name)
            
            # Replace prompt IDs (can be ID string or ARN)
            if "PromptId" in params:
                prompt_id = params["PromptId"]
                if isinstance(prompt_id, str):
                    # Check if it's an ARN
                    if prompt_id.startswith("arn:aws:connect:"):
                        # Extract ID from ARN
                        match = re.search(r'/prompt/([a-f0-9-]+)', prompt_id)
                        if match:
                            prompt_id = match.group(1)
                    
                    prompt_mapping = self.mappings.get(prompt_id)
                    if prompt_mapping:
                        params["PromptId"] = {
                            "Ref": "ConnectPromptId",
                            "name": prompt_mapping.logical_name,
                        }
                        if prompt_mapping.logical_name not in dependencies.prompts:
                            dependencies.prompts.append(prompt_mapping.logical_name)
            
            # Replace hours IDs (can be ID string or ARN)
            if "HoursOfOperationId" in params:
                hours_id = params["HoursOfOperationId"]
                if isinstance(hours_id, str):
                    # Check if it's an ARN
                    if hours_id.startswith("arn:aws:connect:"):
                        # Extract ID from ARN
                        match = re.search(r'/operating-hours/([a-f0-9-]+)', hours_id)
                        if match:
                            hours_id = match.group(1)
                    
                    hours_mapping = self.mappings.get(hours_id)
                    if hours_mapping:
                        params["HoursOfOperationId"] = {
                            "Ref": "ConnectHoursId",
                            "name": hours_mapping.logical_name,
                        }
                        if hours_mapping.logical_name not in dependencies.hours:
                            dependencies.hours.append(hours_mapping.logical_name)
            
            # Replace Lambda ARNs
            for key in ["FunctionArn", "InvokeFunctionArn", "LambdaFunctionARN"]:
                if key in params:
                    arn = params[key]
                    if isinstance(arn, str) and "lambda" in arn.lower():
                        lambda_name = extract_lambda_name_from_arn(arn)
                        if lambda_name:
                            params[key] = {
                                "Ref": "LambdaArn",
                                "name": lambda_name,
                            }
                            if lambda_name not in dependencies.lambdas:
                                dependencies.lambdas.append(lambda_name)
            
            # Replace Lex bot alias ARNs - check multiple parameter names
            for param_name in ["BotAliasArn", "AliasArn"]:
                if param_name in params:
                    arn = params[param_name]
                    if isinstance(arn, str) and "lex" in arn.lower():
                        # Track this Lex reference
                        self._track_lex_reference(arn, dependencies)
                        
                        # Look up in our tracked references
                        lex_info = self.lex_references.get(arn)
                        if lex_info:
                            params[param_name] = {
                                "Ref": "LexBotAliasArn",
                                "name": lex_info["logicalName"],
                                "alias": lex_info["aliasName"],
                            }
                            
                            lex_ref = {"name": lex_info["logicalName"], "alias": lex_info["aliasName"]}
                            if lex_ref not in dependencies.lex_bots:
                                dependencies.lex_bots.append(lex_ref)
            
            # Handle LexV2Bot object structure
            if "LexV2Bot" in params and isinstance(params["LexV2Bot"], dict):
                lex_bot_obj = params["LexV2Bot"]
                if "AliasArn" in lex_bot_obj:
                    arn = lex_bot_obj["AliasArn"]
                    if isinstance(arn, str) and "lex" in arn.lower():
                        # Track this Lex reference
                        self._track_lex_reference(arn, dependencies)
                        
                        # Look up in our tracked references
                        lex_info = self.lex_references.get(arn)
                        if lex_info:
                            lex_bot_obj["AliasArn"] = {
                                "Ref": "LexBotAliasArn",
                                "name": lex_info["logicalName"],
                                "alias": lex_info["aliasName"],
                            }
                            
                            lex_ref = {"name": lex_info["logicalName"], "alias": lex_info["aliasName"]}
                            if lex_ref not in dependencies.lex_bots:
                                dependencies.lex_bots.append(lex_ref)
            
            # Replace flow/module references in InvokeContactFlow
            if action.get("Type") == "InvokeContactFlow":
                flow_id = params.get("ContactFlowId")
                if flow_id and isinstance(flow_id, str):
                    # Check if it's an ARN
                    if flow_id.startswith("arn:aws:connect:"):
                        # Extract ID from ARN
                        match = re.search(r'/contact-flow/([a-f0-9-]+)', flow_id)
                        if match:
                            flow_id = match.group(1)
                    
                    flow_mapping = self.mappings.get(flow_id)
                    if flow_mapping:
                        params["ContactFlowId"] = {
                            "Ref": "ConnectFlowId",
                            "name": flow_mapping.logical_name,
                        }
            
            # Replace module references - check multiple parameter names
            # FlowModuleId is used in various action types
            for param_name in ["ContactFlowModuleId", "FlowModuleId"]:
                if param_name in params:
                    module_id = params[param_name]
                    if isinstance(module_id, str):
                        # Handle module ID with :$LATEST suffix
                        if ":$LATEST" in module_id:
                            module_id = module_id.split(":$LATEST")[0]
                        # Handle dynamic reference like $.Attributes.ModuleName
                        elif module_id.startswith("$."):
                            # Skip dynamic references - they'll be resolved at runtime
                            continue
                        # Check if it's an ARN
                        elif module_id.startswith("arn:aws:connect:"):
                            # Extract ID from ARN
                            match = re.search(r'/flow-module/([a-f0-9-]+)', module_id)
                            if match:
                                module_id = match.group(1)
                        
                        module_mapping = self.mappings.get(module_id)
                        if module_mapping:
                            params[param_name] = {
                                "Ref": "ConnectModuleId",
                                "name": module_mapping.logical_name,
                            }
                            if module_mapping.logical_name not in dependencies.modules:
                                dependencies.modules.append(module_mapping.logical_name)
            
            # Also check for InvokeContactFlowModule action type
            if action.get("Type") == "InvokeContactFlowModule":
                module_id = params.get("ContactFlowModuleId")
                if module_id and isinstance(module_id, str):
                    # Check if it's an ARN
                    if module_id.startswith("arn:aws:connect:"):
                        # Extract ID from ARN
                        match = re.search(r'/flow-module/([a-f0-9-]+)', module_id)
                        if match:
                            module_id = match.group(1)
                    
                    module_mapping = self.mappings.get(module_id)
                    if module_mapping:
                        params["ContactFlowModuleId"] = {
                            "Ref": "ConnectModuleId",
                            "name": module_mapping.logical_name,
                        }
                        if module_mapping.logical_name not in dependencies.modules:
                            dependencies.modules.append(module_mapping.logical_name)
            
            # Process any nested JSON strings in parameters
            # Special handling for Attributes section which often contains ARNs
            if "Attributes" in params and isinstance(params["Attributes"], dict):
                attrs = params["Attributes"]
                for attr_key, attr_value in list(attrs.items()):
                    if isinstance(attr_value, str):
                        # Check for module ARNs in Attributes
                        if attr_value.startswith("arn:aws:connect:") and "/flow-module/" in attr_value:
                            match = re.search(r'/flow-module/([a-f0-9-]+)', attr_value)
                            if match:
                                module_id = match.group(1)
                                module_mapping = self.mappings.get(module_id)
                                if module_mapping:
                                    attrs[attr_key] = {
                                        "Ref": "ConnectModuleId",
                                        "name": module_mapping.logical_name,
                                    }
                                    if module_mapping.logical_name not in dependencies.modules:
                                        dependencies.modules.append(module_mapping.logical_name)
                        # Check for Lex bot ARNs (common attribute names like CallbackLexBot, MainMenuBot, etc.)
                        elif "arn:aws:lex:" in attr_value:
                            # Track this Lex reference
                            self._track_lex_reference(attr_value, dependencies)
                            
                            # Look up in our tracked references
                            lex_info = self.lex_references.get(attr_value)
                            if lex_info:
                                attrs[attr_key] = {
                                    "Ref": "LexBotAliasArn",
                                    "name": lex_info["logicalName"],
                                    "alias": lex_info["aliasName"],
                                }
                                lex_ref = {"name": lex_info["logicalName"], "alias": lex_info["aliasName"]}
                                if lex_ref not in dependencies.lex_bots:
                                    dependencies.lex_bots.append(lex_ref)
                        # Check for other ARNs (queues, flows, Lambda)
                        elif "arn:aws:" in attr_value:
                            ref_obj = self._extract_reference_from_arn_string(attr_value, dependencies)
                            if ref_obj:
                                attrs[attr_key] = ref_obj
            
            # Process other parameter values
            for key, value in list(params.items()):
                if key == "Attributes":
                    continue  # Already processed above
                    
                if isinstance(value, str):
                    if value.strip().startswith("{"):
                        # Might be a stringified JSON object
                        try:
                            nested_json = json.loads(value)
                            processed_nested, dependencies = self._replace_references_in_content(
                                nested_json, dependencies
                            )
                            params[key] = json.dumps(processed_nested)
                        except (json.JSONDecodeError, TypeError):
                            # Not JSON, check if it's an ARN string
                            ref_obj = self._extract_reference_from_arn_string(value, dependencies)
                            if ref_obj:
                                params[key] = ref_obj
                    elif "arn:aws:" in value:
                        # Direct ARN string - replace with reference object
                        ref_obj = self._extract_reference_from_arn_string(value, dependencies)
                        if ref_obj:
                            params[key] = ref_obj
                elif isinstance(value, dict):
                    # Recursively process nested dictionaries
                    processed_dict, dependencies = self._replace_references_in_content(value, dependencies)
                    params[key] = processed_dict
                elif isinstance(value, list):
                    # Recursively process lists
                    processed_list = []
                    for item in value:
                        if isinstance(item, (dict, list)):
                            processed_item, dependencies = self._replace_references_in_content(item, dependencies)
                            processed_list.append(processed_item)
                        elif isinstance(item, str) and "arn:aws:" in item:
                            ref_obj = self._extract_reference_from_arn_string(item, dependencies)
                            if ref_obj:
                                processed_list.append(ref_obj)
                            else:
                                processed_list.append(item)
                        else:
                            processed_list.append(item)
                    params[key] = processed_list
        
        return content, dependencies
    
    def _track_lex_reference(self, arn: str, dependencies: DependencySet) -> None:
        """Track a Lex bot alias ARN reference and resolve it to logical name/alias."""
        if arn in self.lex_references:
            return  # Already tracked
        
        bot_info = extract_lex_bot_info_from_arn(arn)
        if not bot_info:
            return
        
        bot_id, alias_id = bot_info
        
        # Try to find this bot in Lex exports
        lex_bot_data = self._find_lex_bot_by_id(bot_id)
        if not lex_bot_data:
            # Will be validated later - for now just track with what we have
            bot_name = self.lex_bot_mapping.get(bot_id, bot_id)
            alias_name = self.lex_bot_alias_mapping.get((bot_id, alias_id), "dev")
        else:
            bot_name = lex_bot_data["botName"]
            alias_name = lex_bot_data["aliasName"]
        
        self.lex_references[arn] = {
            "logicalName": bot_name,
            "aliasName": alias_name,
            "botId": bot_id,
            "aliasId": alias_id,
            "sourceAliasArn": arn,
        }
    
    def _find_lex_bot_by_id(self, bot_id: str) -> Optional[Dict[str, Any]]:
        """Find Lex bot export data by bot ID."""
        if not self.lex_bot_export_dir or not self.lex_bot_export_dir.exists():
            return None
        
        # Search through Lex bot exports
        for bot_dir in self.lex_bot_export_dir.iterdir():
            if not bot_dir.is_dir():
                continue
            
            # Skip special directories
            if bot_dir.name in ("iam_roles", "expanded"):
                continue
            
            # Check for expanded structure first (preferred)
            expanded_dir = bot_dir / "expanded"
            bot_json_paths = []
            if expanded_dir.exists():
                bot_json_paths.append(expanded_dir / "Bot.json")
            # Also check root of bot directory (some exports might not have expanded/)
            bot_json_paths.append(bot_dir / "Bot.json")
            
            for bot_json in bot_json_paths:
                if bot_json.exists():
                    try:
                        with bot_json.open("r", encoding="utf-8") as f:
                            bot_data = json.load(f)
                            # Check multiple possible field names for bot ID
                            found_id = (
                                bot_data.get("botId") or 
                                bot_data.get("identifier") or 
                                bot_data.get("id")
                            )
                            
                            if found_id == bot_id:
                                # Found the bot - now find alias info
                                bot_name = (
                                    bot_data.get("botName") or 
                                    bot_data.get("name") or 
                                    bot_dir.name
                                )
                                
                                # Try to find alias info from code hook mappings or bot exports
                                alias_name = self.lex_bot_alias_mapping.get((bot_id, None), "dev")
                                
                                return {
                                    "botName": bot_name,
                                    "aliasName": alias_name,
                                    "botId": bot_id,
                                }
                    except Exception as e:
                        # Continue searching other files
                        continue
        
        return None
    
    def _process_metadata_arns(
        self,
        metadata: Dict[str, Any],
        dependencies: DependencySet,
    ) -> None:
        """Process ARNs in metadata without causing recursion."""
        if not isinstance(metadata, dict):
            return
        
        # Process all string values in metadata for ARNs
        for key, value in metadata.items():
            if isinstance(value, str) and "arn:aws:" in value:
                ref_obj = self._extract_reference_from_arn_string(value, dependencies)
                if ref_obj:
                    metadata[key] = ref_obj
            elif isinstance(value, dict):
                # Recursively process nested dicts, but limit depth
                self._process_metadata_arns(value, dependencies)
            elif isinstance(value, list):
                # Process list items
                for i, item in enumerate(value):
                    if isinstance(item, str) and "arn:aws:" in item:
                        ref_obj = self._extract_reference_from_arn_string(item, dependencies)
                        if ref_obj:
                            value[i] = ref_obj
                    elif isinstance(item, dict):
                        self._process_metadata_arns(item, dependencies)
    
    def _process_transitions(
        self,
        transitions: Dict[str, Any],
        dependencies: DependencySet,
    ) -> Tuple[Dict[str, Any], DependencySet]:
        """Process transitions which may contain references."""
        if not isinstance(transitions, dict):
            return transitions, dependencies
        
        processed = {}
        for key, value in transitions.items():
            if isinstance(value, list):
                # Error transitions list
                processed_list = []
                for item in value:
                    if isinstance(item, dict):
                        processed_item, dependencies = self._replace_references_in_content(item, dependencies)
                        processed_list.append(processed_item)
                    else:
                        processed_list.append(item)
                processed[key] = processed_list
            elif isinstance(value, dict):
                # Nested transition object
                processed_value, dependencies = self._replace_references_in_content(value, dependencies)
                processed[key] = processed_value
            else:
                processed[key] = value
        
        return processed, dependencies
    
    def _extract_reference_from_arn_string(
        self,
        value: str,
        dependencies: DependencySet,
    ) -> Optional[Dict[str, Any]]:
        """Extract a reference object from an ARN string.
        
        Returns the reference object if the string is a single ARN, None otherwise.
        """
        # Check for Connect ARNs (including flow-module)
        connect_arn_pattern = re.compile(
            r'^arn:aws:connect:[a-z0-9-]+:\d+:instance/[a-f0-9-]+/'
            r'(operating-hours|prompt|queue|contact-flow|flow-module)/([a-f0-9-]+)$'
        )
        
        match = connect_arn_pattern.match(value.strip())
        if match:
            resource_type = match.group(1)
            resource_id = match.group(2)
            
            type_map = {
                "operating-hours": ("hours_of_operation", "ConnectHoursId", "hours"),
                "prompt": ("prompt", "ConnectPromptId", "prompts"),
                "queue": ("queue", "ConnectQueueId", "queues"),
                "contact-flow": ("contact_flow", "ConnectFlowId", None),
                "flow-module": ("contact_flow_module", "ConnectModuleId", "modules"),
            }
            
            mapped_type, ref_type, dep_list = type_map.get(resource_type, (None, None, None))
            if mapped_type:
                mapping = self.mappings.get(resource_id)
                if mapping:
                    # Track dependencies
                    if dep_list == "hours" and mapping.logical_name not in dependencies.hours:
                        dependencies.hours.append(mapping.logical_name)
                    elif dep_list == "prompts" and mapping.logical_name not in dependencies.prompts:
                        dependencies.prompts.append(mapping.logical_name)
                    elif dep_list == "queues" and mapping.logical_name not in dependencies.queues:
                        dependencies.queues.append(mapping.logical_name)
                    elif dep_list == "modules" and mapping.logical_name not in dependencies.modules:
                        dependencies.modules.append(mapping.logical_name)
                    
                    return {
                        "Ref": ref_type,
                        "name": mapping.logical_name,
                    }
        
        # Check for Lambda ARNs
        lambda_arn_pattern = re.compile(r'^arn:aws:lambda:[^\s"\']+$')
        if lambda_arn_pattern.match(value.strip()):
            lambda_name = extract_lambda_name_from_arn(value)
            if lambda_name:
                if lambda_name not in dependencies.lambdas:
                    dependencies.lambdas.append(lambda_name)
                return {
                    "Ref": "LambdaArn",
                    "name": lambda_name,
                }
        
        # Check for Lex bot alias ARNs
        lex_arn_pattern = re.compile(r'^arn:aws:lex:[^\s"\']+$')
        if lex_arn_pattern.match(value.strip()):
            # Track this Lex reference
            self._track_lex_reference(value, dependencies)
            
            # Look up in our tracked references
            lex_info = self.lex_references.get(value)
            if lex_info:
                lex_ref = {"name": lex_info["logicalName"], "alias": lex_info["aliasName"]}
                if lex_ref not in dependencies.lex_bots:
                    dependencies.lex_bots.append(lex_ref)
                return {
                    "Ref": "LexBotAliasArn",
                    "name": lex_info["logicalName"],
                    "alias": lex_info["aliasName"],
                }
        
        return None
    
    def _validate_flow_content(self, content: Dict[str, Any]) -> List[str]:
        """Validate Connect flow content for common issues."""
        errors: List[str] = []
        
        if not isinstance(content, dict):
            return errors
        
        actions = content.get("Actions", [])
        for action in actions:
            action_type = action.get("Type")
            params = action.get("Parameters", {})
            transitions = action.get("Transitions", {})
            
            # Check for InputTimeLimitSeconds without InputTimeLimitExceeded transition
            if "InputTimeLimitSeconds" in params:
                has_timeout_transition = False
                error_transitions = transitions.get("Errors", [])
                for err_trans in error_transitions:
                    if err_trans.get("ErrorType") == "InputTimeLimitExceeded":
                        has_timeout_transition = True
                        break
                
                if not has_timeout_transition:
                    errors.append(
                        f"Action {action.get('Identifier')} has InputTimeLimitSeconds "
                        f"but missing InputTimeLimitExceeded transition"
                    )
            
            # Check for StoreInput with missing error transitions
            if params.get("StoreInput") == "True":
                if action_type in ["GetParticipantInput", "GetCustomerInput"]:
                    required_errors = ["NoMatch", "NoInput"]
                    error_types = [e.get("ErrorType") for e in transitions.get("Errors", [])]
                    for req_err in required_errors:
                        if req_err not in error_types:
                            errors.append(
                                f"Action {action.get('Identifier')} has StoreInput=True "
                                f"but missing {req_err} error transition"
                            )
        
        return errors
    
    def _has_cross_account_lex_references(self, content: Dict[str, Any]) -> Tuple[bool, List[Dict[str, Any]]]:
        """Check if content has cross-account Lex bot references.
        
        Returns:
            Tuple of (has_cross_account_refs, list_of_cross_account_refs)
        """
        if not self.lex_bot_export_dir or not self.lex_bot_export_dir.exists():
            return False, []
        
        # Extract account ID from Connect instance ARN
        instance_account_match = re.search(r':(\d{12}):', self.instance_arn)
        instance_account = instance_account_match.group(1) if instance_account_match else None
        
        cross_account_refs = []
        
        # Recursively search for Lex bot ARNs in content
        def find_lex_arns(obj: Any, path: str = "") -> None:
            if isinstance(obj, dict):
                for key, value in obj.items():
                    current_path = f"{path}.{key}" if path else key
                    if isinstance(value, str) and value.startswith("arn:aws:lex:"):
                        # Extract account from Lex ARN
                        arn_account_match = re.search(r':(\d{12}):', value)
                        arn_account = arn_account_match.group(1) if arn_account_match else None
                        
                        if arn_account and instance_account and arn_account != instance_account:
                            # Extract bot ID from ARN (format: arn:aws:lex:region:account:bot-alias/botId/aliasId)
                            bot_id_match = re.search(r'/bot-alias/([^/]+)/', value)
                            bot_id = bot_id_match.group(1) if bot_id_match else "unknown"
                            
                            cross_account_refs.append({
                                "botId": bot_id,
                                "botAliasArn": value,
                                "lexAccount": arn_account,
                                "connectAccount": instance_account,
                                "path": current_path,
                            })
                    elif isinstance(value, (dict, list)):
                        find_lex_arns(value, current_path)
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    find_lex_arns(item, f"{path}[{i}]" if path else f"[{i}]")
        
        find_lex_arns(content)
        return len(cross_account_refs) > 0, cross_account_refs
    
    def export_contact_flow_modules(self) -> None:
        """Export contact flow modules with content processing."""
        modules = paginate(
            self.connect_client.list_contact_flow_modules,
            "ContactFlowModulesSummaryList",
            InstanceId=self.instance_id,
            MaxResults=100,
        )
        
        for summary in modules:
            module_id = summary["Id"]
            name = summary.get("Name") or module_id
            
            if is_default_resource("contact_flow_module", name):
                print(f"  Skipping default contact flow module: {name}")
                continue
            
            logical_name = safe_logical_name(name)
            print(f"  Exporting contact flow module: {name} -> {logical_name}")
            
            try:
                resp = self.connect_client.describe_contact_flow_module(
                    InstanceId=self.instance_id,
                    ContactFlowModuleId=module_id,
                )
                data = resp.get("ContactFlowModule", {})
            except (ClientError, BotoCoreError) as e:
                print(f"    ERROR: Failed to describe module: {e}")
                continue
            
            # Process content
            raw_content = data.get("Content")
            if isinstance(raw_content, str):
                try:
                    content = json.loads(raw_content)
                except json.JSONDecodeError:
                    print(f"    WARNING: Could not parse module content JSON")
                    content = {}
            else:
                content = raw_content or {}
            
            # Check for cross-account Lex references BEFORE processing
            has_cross_account, cross_account_refs = self._has_cross_account_lex_references(content)
            if has_cross_account:
                print(f"    SKIPPING: Module has cross-account Lex bot references")
                self.skipped_resources.append({
                    "resourceType": "contact_flow_module",
                    "resourceId": module_id,
                    "logicalName": logical_name,
                    "name": name,
                    "reason": "cross_account_lex_references",
                    "crossAccountLexReferences": cross_account_refs,
                })
                continue
            
            # Replace references in content
            dependencies = DependencySet()
            processed_content, dependencies = self._replace_references_in_content(
                content, dependencies
            )
            
            # Validate content
            validation_errors = self._validate_flow_content(processed_content)
            if validation_errors:
                print(f"    WARNING: Validation errors found:")
                for err in validation_errors:
                    print(f"      - {err}")
            
            export_data = {
                "logicalName": logical_name,
                "name": name,
                "description": data.get("Description", ""),
                "type": "CONTACT_FLOW_MODULE",
                "content": processed_content,
            }
            
            # Register mapping
            self._register_mapping(module_id, logical_name, "contact_flow_module")
            
            # Add to inventory
            self.inventory["modules"].append({
                "logicalName": logical_name,
                "name": name,
            })
            
            # Save raw export for debugging
            raw_file_path = self.output_dir / "raw" / "modules" / f"{logical_name}_{module_id}.json"
            with raw_file_path.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
            
            # Write processed file
            file_path = self.output_dir / "modules" / f"{logical_name}.json"
            with file_path.open("w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2)
            
            self.exported_resources["modules"].append(logical_name)
    
    def export_contact_flows(self) -> None:
        """Export contact flows with dependencies tracking."""
        flows = paginate(
            self.connect_client.list_contact_flows,
            "ContactFlowSummaryList",
            InstanceId=self.instance_id,
            MaxResults=100,
        )
        
        for summary in flows:
            flow_id = summary["Id"]
            name = summary.get("Name") or flow_id
            
            if is_default_resource("contact_flow", name):
                print(f"  Skipping default contact flow: {name}")
                continue
            
            logical_name = safe_logical_name(name)
            print(f"  Exporting contact flow: {name} -> {logical_name}")
            
            try:
                resp = self.connect_client.describe_contact_flow(
                    InstanceId=self.instance_id,
                    ContactFlowId=flow_id,
                )
                data = resp.get("ContactFlow", {})
            except (ClientError, BotoCoreError) as e:
                print(f"    ERROR: Failed to describe flow: {e}")
                continue
            
            # Process content
            raw_content = data.get("Content")
            if isinstance(raw_content, str):
                try:
                    content = json.loads(raw_content)
                except json.JSONDecodeError:
                    print(f"    WARNING: Could not parse flow content JSON")
                    content = {}
            else:
                content = raw_content or {}
            
            # Check for cross-account Lex references BEFORE processing
            has_cross_account, cross_account_refs = self._has_cross_account_lex_references(content)
            if has_cross_account:
                print(f"    SKIPPING: Flow has cross-account Lex bot references")
                self.skipped_resources.append({
                    "resourceType": "contact_flow",
                    "resourceId": flow_id,
                    "logicalName": logical_name,
                    "name": name,
                    "reason": "cross_account_lex_references",
                    "crossAccountLexReferences": cross_account_refs,
                })
                continue
            
            # Replace references in content
            dependencies = DependencySet()
            processed_content, dependencies = self._replace_references_in_content(
                content, dependencies
            )
            
            # Validate content
            validation_errors = self._validate_flow_content(processed_content)
            if validation_errors:
                print(f"    WARNING: Validation errors found:")
                for err in validation_errors:
                    print(f"      - {err}")
            
            export_data = {
                "logicalName": logical_name,
                "name": name,
                "description": data.get("Description", ""),
                "type": data.get("Type", "CONTACT_FLOW"),
                "tags": data.get("Tags", {}),
                "dependencies": {
                    "queues": dependencies.queues,
                    "prompts": dependencies.prompts,
                    "modules": dependencies.modules,
                    "lexBots": dependencies.lex_bots,
                    "lambdas": dependencies.lambdas,
                    "hours": dependencies.hours,
                },
                "content": processed_content,
            }
            
            # Register mapping
            self._register_mapping(flow_id, logical_name, "contact_flow")
            
            # Add to inventory
            self.inventory["flows"].append({
                "logicalName": logical_name,
                "name": name,
            })
            
            # Save raw export for debugging
            raw_file_path = self.output_dir / "raw" / "flows" / f"{logical_name}_{flow_id}.json"
            with raw_file_path.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
            
            # Write processed file
            file_path = self.output_dir / "flows" / f"{logical_name}.json"
            with file_path.open("w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2)
            
            self.exported_resources["flows"].append(logical_name)
    
    def create_manifest(self) -> None:
        """Create manifest.json with deploy order and validation rules."""
        from datetime import datetime, timezone
        
        manifest = {
            "exportVersion": "1.0",
            "source": {
                "connectInstance": {
                    "instanceAlias": self.instance_alias,
                    "instanceArn": self.instance_arn,
                    "region": self.region,
                },
                "exportedAt": datetime.now(timezone.utc).isoformat(),
            },
            "target": {
                "connectInstanceRef": {
                    "Ref": "ConnectInstanceArn",
                    "name": safe_logical_name(self.instance_alias),
                },
            },
            "deployOrder": [
                "hours",
                "prompts",
                "queues",
                "routing_profiles",
                "modules",
                "flows",
            ],
            "validation": {
                "failOnUnresolvedRefs": True,
                "failOnMissingTimeoutTransitions": True,
            },
        }
        
        file_path = self.output_dir / "manifest.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    
    def create_export_map(self) -> None:
        """Create optional debug mapping file."""
        export_map = {
            "sourceIdToLogicalName": {
                mapping.source_id: {
                    "logicalName": mapping.logical_name,
                    "resourceType": mapping.resource_type,
                }
                for mapping in self.mappings.values()
            }
        }
        
        file_path = self.output_dir / "_export_map.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(export_map, f, indent=2)
    
    def create_skipped_resources(self) -> None:
        """Create skipped_resources.json with flows/modules skipped due to cross-account Lex references."""
        if not self.skipped_resources:
            return
        
        from datetime import datetime, timezone
        
        # Extract account ID from Connect instance ARN
        instance_account_match = re.search(r':(\d{12}):', self.instance_arn)
        instance_account = instance_account_match.group(1) if instance_account_match else None
        
        skipped_data = {
            "instanceAlias": self.instance_alias,
            "instanceId": self.instance_id,
            "instanceArn": self.instance_arn,
            "instanceAccount": instance_account,
            "region": self.region,
            "skippedAt": datetime.now(timezone.utc).isoformat(),
            "totalSkipped": len(self.skipped_resources),
            "reason": "cross_account_lex_references",
            "skippedResources": self.skipped_resources,
        }
        
        file_path = self.output_dir / "skipped_resources.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(skipped_data, f, indent=2)
    
    def create_inventory(self) -> None:
        """Create inventory.json with all exported resources including Lex inventory."""
        # Collect Lambda function names from dependencies
        lambda_inventory = []
        lambda_names_seen = set()
        
        # Scan all flows and modules for dependencies
        for flow_name in self.exported_resources["flows"]:
            flow_file = self.output_dir / "flows" / f"{flow_name}.json"
            if flow_file.exists():
                try:
                    with flow_file.open("r", encoding="utf-8") as f:
                        flow_data = json.load(f)
                        deps = flow_data.get("dependencies", {})
                        
                        # Collect Lambda names
                        for lambda_name in deps.get("lambdas", []):
                            if lambda_name not in lambda_names_seen:
                                lambda_inventory.append({
                                    "logicalName": lambda_name,
                                    "functionName": lambda_name,
                                })
                                lambda_names_seen.add(lambda_name)
                except Exception as e:
                    print(f"    WARNING: Could not read flow {flow_name} for inventory: {e}")
        
        # Also scan modules
        for module_name in self.exported_resources["modules"]:
            module_file = self.output_dir / "modules" / f"{module_name}.json"
            if module_file.exists():
                try:
                    with module_file.open("r", encoding="utf-8") as f:
                        module_data = json.load(f)
                        # Modules don't have dependencies field, but we can scan content
                        content = module_data.get("content", {})
                        # Walk content to find Lambda references
                        self._extract_lambda_refs_from_content(content, lambda_inventory, lambda_names_seen)
                except Exception as e:
                    print(f"    WARNING: Could not read module {module_name} for inventory: {e}")
        
        # Build Lex inventory from tracked references
        lex_bots_list = []
        lex_reference_index = {}
        
        # Group by logical name to build bot entries
        bots_by_name: Dict[str, Dict[str, Any]] = {}
        
        for arn, lex_info in self.lex_references.items():
            logical_name = lex_info["logicalName"]
            alias_name = lex_info["aliasName"]
            bot_id = lex_info["botId"]
            alias_id = lex_info["aliasId"]
            
            if logical_name not in bots_by_name:
                bots_by_name[logical_name] = {
                    "logicalName": logical_name,
                    "botName": logical_name,
                    "locale": "en_US",  # Default, could be enhanced
                    "source": {
                        "botId": bot_id,
                        "botAliasId": alias_id,
                        "botAliasArn": arn,
                    },
                    "deploy": {
                        "aliasName": alias_name,
                        "createAlias": True,
                    },
                }
            
            # Add to reference index
            lex_reference_index[arn] = {
                "logicalName": logical_name,
                "aliasName": alias_name,
            }
        
        lex_bots_list = sorted(bots_by_name.values(), key=lambda x: x["logicalName"])
        
        # Validate all Lex references can be mapped
        self._validate_lex_references()
        
        inventory = {
            "queues": sorted(self.inventory["queues"], key=lambda x: x["logicalName"]),
            "prompts": sorted(self.inventory["prompts"], key=lambda x: x["logicalName"]),
            "hours": sorted(self.inventory["hours"], key=lambda x: x["logicalName"]),
            "modules": sorted(self.inventory.get("modules", []), key=lambda x: x.get("logicalName", "")),
            "flows": sorted(self.inventory.get("flows", []), key=lambda x: x.get("logicalName", "")),
            "lex": {
                "bots": lex_bots_list,
                "referenceIndex": {
                    "bySourceAliasArn": lex_reference_index,
                },
            },
            "lambdas": sorted(lambda_inventory, key=lambda x: x["logicalName"]),
        }
        
        file_path = self.output_dir / "inventory.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(inventory, f, indent=2)
    
    def _validate_lex_references(self) -> None:
        """Validate that all Lex references can be mapped to Lex bot exports.
        
        NOTE: This validation now only checks for same-account bots that are missing.
        Cross-account Lex bot references cause flows/modules to be skipped during export,
        and are logged in skipped_resources.json.
        
        This is MANDATORY - export will fail if any same-account Lex bot cannot be mapped.
        """
        if not self.lex_bot_export_dir or not self.lex_bot_export_dir.exists():
            raise RuntimeError(
                f"Lex bot export directory not found: {self.lex_bot_export_dir}\n"
                f"Cannot validate Lex references - export cannot proceed.\n"
                f"Please export Lex bots first using export_lex_bots_latest.py"
            )
        
        # Extract account ID from Connect instance ARN for comparison
        instance_account_match = re.search(r':(\d{12}):', self.instance_arn)
        instance_account = instance_account_match.group(1) if instance_account_match else None
        
        missing_bots = []
        
        for arn, lex_info in self.lex_references.items():
            bot_id = lex_info["botId"]
            bot_name = lex_info["logicalName"]
            
            # Extract account from Lex ARN
            arn_account_match = re.search(r':(\d{12}):', arn)
            arn_account = arn_account_match.group(1) if arn_account_match else None
            
            # Skip cross-account bots - those flows/modules are already skipped
            is_cross_account = arn_account and instance_account and arn_account != instance_account
            if is_cross_account:
                continue  # Cross-account bots are handled by skipping flows/modules
            
            # Check if bot exists in exports using the same search logic as _find_lex_bot_by_id
            bot_found = False
            for bot_dir in self.lex_bot_export_dir.iterdir():
                if not bot_dir.is_dir():
                    continue
                
                # Skip special directories
                if bot_dir.name in ("iam_roles", "expanded"):
                    continue
                
                # Check for expanded structure first (preferred)
                expanded_dir = bot_dir / "expanded"
                bot_json_paths = []
                if expanded_dir.exists():
                    bot_json_paths.append(expanded_dir / "Bot.json")
                # Also check root of bot directory
                bot_json_paths.append(bot_dir / "Bot.json")
                
                for bot_json in bot_json_paths:
                    if bot_json.exists():
                        try:
                            with bot_json.open("r", encoding="utf-8") as f:
                                bot_data = json.load(f)
                                # Check multiple possible field names for bot ID
                                found_id = (
                                    bot_data.get("botId") or 
                                    bot_data.get("identifier") or 
                                    bot_data.get("id")
                                )
                                
                                if found_id == bot_id:
                                    bot_found = True
                                    break
                        except Exception:
                            continue
                    
                    if bot_found:
                        break
                
                if bot_found:
                    break
            
            if not bot_found:
                account_note = f" [Lex bot account: {arn_account}]" if arn_account else ""
                
                missing_bots.append({
                    "botId": bot_id,
                    "botName": bot_name,
                    "aliasArn": arn,
                    "accountNote": account_note,
                })
        
        if missing_bots:
            # Print debug info to help diagnose
            print(f"\n    ERROR: {len(missing_bots)} Lex bot reference(s) cannot be mapped to exports")
            print(f"    DEBUG: Searching in: {self.lex_bot_export_dir}")
            print(f"    DEBUG: Available bot directories and their IDs:")
            bot_id_map = {}
            for bot_dir in sorted(self.lex_bot_export_dir.iterdir()):
                if bot_dir.is_dir() and bot_dir.name not in ("iam_roles", "expanded"):
                    # Try to read bot ID from this directory
                    bot_id_found = None
                    for bot_json_path in [bot_dir / "expanded" / "Bot.json", bot_dir / "Bot.json"]:
                        if bot_json_path.exists():
                            try:
                                with bot_json_path.open("r", encoding="utf-8") as f:
                                    bot_data = json.load(f)
                                    bot_id_found = (
                                        bot_data.get("botId") or 
                                        bot_data.get("identifier") or 
                                        bot_data.get("id")
                                    )
                                    if bot_id_found:
                                        bot_id_map[bot_id_found] = bot_dir.name
                                    break
                            except Exception:
                                continue
                    if bot_id_found:
                        print(f"      - {bot_dir.name}: bot_id={bot_id_found}")
            
            # Show which bot IDs are missing
            print(f"\n    DEBUG: Missing bot IDs referenced in Connect flows:")
            for mb in missing_bots:
                print(f"      - {mb['botId']} ({mb['botName']}){mb['accountNote']}")
                print(f"        ARN: {mb['aliasArn']}")
            
            # Check if these might be in a different account
            missing_bot_ids = {mb['botId'] for mb in missing_bots}
            print(f"\n    DEBUG: Checking if missing bots exist with different names...")
            print(f"    DEBUG: Total bots exported: {len(bot_id_map)}")
            print(f"    DEBUG: Missing bot IDs: {sorted(missing_bot_ids)}")
            
            error_msg = "\n".join([
                f"  - Bot ID {mb['botId']} ({mb['botName']}){mb['accountNote']}"
                for mb in missing_bots
            ])
            
            # Extract all referenced accounts
            referenced_accounts = set()
            for mb in missing_bots:
                arn_account_match = re.search(r':(\d{12}):', mb['aliasArn'])
                if arn_account_match:
                    referenced_accounts.add(arn_account_match.group(1))
            
            raise RuntimeError(
                f"Export validation FAILED: Same-account Lex bot references found in Connect flows/modules "
                f"that cannot be mapped to Lex bot exports.\n\n"
                f"Missing bots:\n{error_msg}\n\n"
                f"This is a MANDATORY validation - export cannot proceed.\n"
                f"NOTE: Flows/modules with cross-account Lex bot references are automatically skipped "
                f"and logged in skipped_resources.json\n\n"
                f"SOLUTION:\n"
                f"  1. Export Lex bots from the Connect instance account ({instance_account})\n"
                f"  2. Run: python scripts/export_lex_bots_latest.py --profile <profile> --region {self.region}\n"
                f"  3. Ensure all exported bots are in: {self.lex_bot_export_dir}\n"
                f"  4. Re-run this Connect export script\n\n"
                f"Current status:\n"
                f"  - Lex export directory: {self.lex_bot_export_dir}\n"
                f"  - Connect instance: {self.instance_alias} ({self.instance_id}) in account {instance_account}\n"
                f"  - Total bots exported: {len(bot_id_map)}\n"
                f"  - Missing same-account bots: {len(missing_bots)}"
            )
    
    def _extract_lambda_refs_from_content(
        self,
        content: Any,
        lambda_inventory: List[Dict[str, Any]],
        lambda_names_seen: Set[str],
    ) -> None:
        """Recursively extract Lambda references from content."""
        if isinstance(content, dict):
            # Check for Lambda references
            for key in ["FunctionArn", "InvokeFunctionArn", "LambdaFunctionARN"]:
                if key in content:
                    value = content[key]
                    if isinstance(value, dict) and value.get("Ref") == "LambdaArn":
                        lambda_name = value.get("name")
                        if lambda_name and lambda_name not in lambda_names_seen:
                            lambda_inventory.append({
                                "logicalName": lambda_name,
                                "functionName": lambda_name,
                            })
                            lambda_names_seen.add(lambda_name)
            
            # Recurse into nested structures
            for value in content.values():
                self._extract_lambda_refs_from_content(value, lambda_inventory, lambda_names_seen)
        
        elif isinstance(content, list):
            for item in content:
                self._extract_lambda_refs_from_content(item, lambda_inventory, lambda_names_seen)
    
    
    def export_all(self) -> None:
        """Export all resources in the correct order."""
        print(f"\nExporting Connect resources for instance: {self.instance.get('InstanceAlias', self.instance_id)}")
        
        # Export in dependency order
        self.export_hours_of_operation()
        self.export_prompts()
        self.export_queues()
        self.export_routing_profiles()
        self.export_contact_flow_modules()
        self.export_contact_flows()
        
        # Create manifest, inventory, debug map, and skipped resources
        self.create_manifest()
        self.create_inventory()
        self.create_export_map()
        self.create_skipped_resources()
        
        print(f"\nExport complete. Resources exported:")
        for resource_type, resources in self.exported_resources.items():
            if resources:
                print(f"  {resource_type}: {len(resources)}")
        
        if self.skipped_resources:
            print(f"\nSkipped resources: {len(self.skipped_resources)}")
            for skipped in self.skipped_resources:
                print(f"  - {skipped['resourceType']}: {skipped['name']} (reason: {skipped['reason']})")


def load_lex_bot_mapping(lex_dir: Path, lex_code_hook_mappings_file: Optional[Path] = None) -> Tuple[Dict[str, str], Dict[Tuple[str, str], str]]:
    """Load Lex bot ID to name mapping and alias mappings from exported Lex bots.
    
    Returns:
        (bot_id -> bot_name mapping, (bot_id, alias_id) -> alias_name mapping)
    """
    bot_mapping: Dict[str, str] = {}
    alias_mapping: Dict[Tuple[str, str], str] = {}
    
    # Try to load from lex_code_hook_mappings.json first (more complete)
    if lex_code_hook_mappings_file and lex_code_hook_mappings_file.exists():
        try:
            with lex_code_hook_mappings_file.open("r", encoding="utf-8") as f:
                mappings_data = json.load(f)
                bots = mappings_data.get("bots", {})
                
                for bot_id, bot_info in bots.items():
                    bot_name = bot_info.get("bot_name")
                    if bot_name:
                        bot_mapping[bot_id] = bot_name
                    
                    # Extract alias mappings
                    aliases = bot_info.get("aliases", {})
                    for alias_id, alias_info in aliases.items():
                        alias_name = alias_info.get("bot_alias_name") or alias_id
                        alias_mapping[(bot_id, alias_id)] = alias_name
        except Exception as e:
            print(f"  WARNING: Could not load Lex mappings from {lex_code_hook_mappings_file}: {e}")
    
    # Fallback: scan bot exports directly
    if not bot_mapping and lex_dir.exists():
        for bot_dir in lex_dir.iterdir():
            if not bot_dir.is_dir():
                continue
            
            # Check for expanded structure
            expanded_dir = bot_dir / "expanded"
            if expanded_dir.exists():
                bot_json = expanded_dir / "Bot.json"
                if bot_json.exists():
                    try:
                        with bot_json.open("r", encoding="utf-8") as f:
                            bot_data = json.load(f)
                            bot_id = bot_data.get("botId") or bot_data.get("identifier")
                            bot_name = bot_data.get("botName") or bot_data.get("name") or bot_dir.name
                            if bot_id and bot_name:
                                bot_mapping[bot_id] = bot_name
                    except Exception:
                        pass
    
    return bot_mapping, alias_mapping


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Export Amazon Connect resources in CDK-compatible format. "
            "Exports hours, prompts, queues, routing profiles, modules, and flows "
            "with logical names and placeholder references."
        )
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile to use (default: ocfo_test)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region to use (default: us-east-1)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Output directory for exports. Defaults to "
            "<script_dir>/resources/connect"
        ),
    )
    parser.add_argument(
        "--lex-dir",
        default=None,
        help=(
            "Directory containing Lex bot exports for bot name mapping. "
            "Defaults to <script_dir>/resources/lexbots"
        ),
    )
    parser.add_argument(
        "--lex-mappings",
        default=None,
        help=(
            "Path to lex_code_hook_mappings.json file for Lex bot/alias mapping. "
            "Defaults to <script_dir>/output/lex_code_hook_mappings.json"
        ),
    )
    parser.add_argument(
        "--instance-id",
        default=None,
        help="Specific Connect instance ID to export (if omitted, exports from all instances)",
    )
    
    args = parser.parse_args()
    profile: str = args.profile
    region: str = args.region
    
    script_dir = Path(__file__).resolve().parent
    
    if args.output_dir:
        base_output_dir = Path(args.output_dir).expanduser().resolve()
    else:
        base_output_dir = script_dir / "resources" / "connect"
    
    if args.lex_dir:
        lex_dir = Path(args.lex_dir).expanduser().resolve()
    else:
        lex_dir = script_dir / "resources" / "lexbots"
    
    if args.lex_mappings:
        lex_mappings_file = Path(args.lex_mappings).expanduser().resolve()
    else:
        lex_mappings_file = script_dir / "output" / "lex_code_hook_mappings.json"
    
    # Always start fresh - delete the entire connect export directory
    print(f"Cleaning export directory for fresh start: {base_output_dir}")
    if base_output_dir.exists():
        shutil.rmtree(base_output_dir, ignore_errors=True)
        print(f"  Deleted existing export directory")
    base_output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Using AWS profile '{profile}' in region '{region}'.")
    print(f"Export directory: {base_output_dir}")
    
    try:
        connect_client = get_connect_client(profile, region)
    except Exception as e:
        raise SystemExit(f"Failed to create Amazon Connect client: {e}")
    
    try:
        instances = list_instances(connect_client)
    except (ClientError, BotoCoreError) as e:
        raise SystemExit(f"Failed to list Amazon Connect instances: {e}")
    
    if not instances:
        print("No Amazon Connect instances found in this region/account.")
        return
    
    # Filter by instance ID if specified
    if args.instance_id:
        instances = [inst for inst in instances if inst["Id"] == args.instance_id]
        if not instances:
            print(f"No instance found with ID: {args.instance_id}")
            return
    
    print(f"Found {len(instances)} instance(s).")
    
    # Load Lex bot mapping
    lex_bot_mapping, lex_alias_mapping = load_lex_bot_mapping(lex_dir, lex_mappings_file)
    if lex_bot_mapping:
        print(f"Loaded {len(lex_bot_mapping)} Lex bot mappings")
    if lex_alias_mapping:
        print(f"Loaded {len(lex_alias_mapping)} Lex alias mappings")
    
    # Create base output directory (don't delete - we'll create instance subdirectories)
    base_output_dir.mkdir(parents=True, exist_ok=True)
    instances_dir = base_output_dir / "instances"
    instances_dir.mkdir(parents=True, exist_ok=True)
    
    # Export each instance
    for instance in instances:
        # Clean instance-specific directory
        instance_alias = instance.get("InstanceAlias") or instance["Id"]
        instance_dir_name = safe_logical_name(instance_alias)
        instance_output_dir = instances_dir / instance_dir_name
        if instance_output_dir.exists():
            shutil.rmtree(instance_output_dir, ignore_errors=True)
        
        exporter = ConnectResourceExporter(
            connect_client=connect_client,
            instance=instance,
            base_output_dir=base_output_dir,
            region=region,
            lex_bot_mapping=lex_bot_mapping,
            lex_alias_mapping=lex_alias_mapping,
            lex_bot_export_dir=lex_dir,
        )
        exporter.export_all()
    
    print("\nAll exports complete.")


if __name__ == "__main__":
    main()
