"""
Queues Stack for Amazon Connect.

Creates queue resources from:
1. Discovered queues in resources/connect/instances/{instance}/queues/
2. Defined queue configurations for standard queue types

Instance folder naming: {domain}-aws-{env} (e.g., ocio-aws-test for test)

IMPORTANT: Queue names are deployed EXACTLY as defined in the JSON files
to ensure flows and routing profiles can reference them correctly.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Sequence

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect

try:
    from ..utils.resource_discovery import (
        get_instance_folder_for_environment,
        RESOURCES_DIR,
    )
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        get_instance_folder_for_environment,
        RESOURCES_DIR,
    )


# Hours name to key mapping for resolving hours references
HOURS_NAME_TO_KEY = {
    "OCIO-Hours": "ocio",
    "OCIO-Callback-Hours": "ocio_callback",
    "SD-Callback-Hours": "sd_callback",
    "CCU-Hours": "ccu",
    "CCU-Callback-Hours": "ccu_callback",
    "OFT-Hours": "oft",
    "OFT-Callback-Hours": "oft_callback",
    "DIFS-Hours": "difs",
    "DIFS-Callback-Hours": "difs_callback",
}


class QueuesStack(Stack):
    """
    Creates queue resources for a Connect instance.
    
    Discovers queues from resources/connect/instances/{instance}/queues/ folder
    and creates them with proper hours associations.
    
    Queue names are preserved exactly as defined in JSON to match flow references.
    """
    
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn: str,
        hours_arn_lookup: Dict[str, str],
        queue_whitelist: Iterable[str] | None = None,
        precreated_queue_arns: Dict[str, str] | None = None,
        instance_folder: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = connect_instance_arn

        # Determine instance folder
        if not instance_folder:
            domain = project.split("-")[0] if "-" in project else project
            instance_folder = get_instance_folder_for_environment(domain, environment_name)

        # Load discovered queues from resources
        discovered_queues = self._load_discovered_queues(instance_folder)
        print(f"[QueuesStack] Discovered {len(discovered_queues)} queues from {instance_folder}")
        for q_name in discovered_queues:
            print(f"[QueuesStack]   - {q_name}")

        precreated_queue_arns = precreated_queue_arns or {}

        # Store ARNs directly - no SSM parameters
        self.queue_arns: Dict[str, str] = {}

        # Process BasicQueue separately (always exists in Connect instances)
        if precreated_queue_arns.get("BasicQueue"):
            self.queue_arns["BasicQueue"] = precreated_queue_arns["BasicQueue"]
            print(f"[QueuesStack] Using pre-existing BasicQueue ARN")

        # Create queues from discovered JSON files
        for queue_name, queue_data in discovered_queues.items():
            # Skip BasicQueue (use pre-existing)
            if queue_name.lower() in ("basicqueue", "basic queue"):
                continue
            
            # Get the exact display name from JSON - NO PROJECT PREFIX
            display_name = queue_data.get("name", queue_name)
            description = queue_data.get("description", f"Queue: {display_name}")
            
            # Resolve hours of operation
            hours_config = queue_data.get("hoursOfOperation", {})
            hours_name = hours_config.get("name", "")
            hours_arn = self._resolve_hours_arn(hours_name, hours_arn_lookup)
            
            if not hours_arn:
                print(f"[QueuesStack] Warning: No hours ARN found for '{hours_name}' in queue {queue_name}, using first available")
                if hours_arn_lookup:
                    hours_arn = next(iter(hours_arn_lookup.values()))
                else:
                    print(f"[QueuesStack] Error: No hours available for {queue_name}, skipping")
                    continue

            # Create safe logical ID for CDK
            safe_id = re.sub(r"[^A-Za-z0-9]", "", queue_name)

            # Get optional outbound caller config
            outbound_config = queue_data.get("outboundCallerConfig", {})
            outbound_caller_id_name = outbound_config.get("outboundCallerIdName")

            # Create the queue with EXACT name from JSON
            queue_resource = connect.CfnQueue(
                self,
                f"{safe_id}Queue",
                hours_of_operation_arn=hours_arn,
                instance_arn=instance_arn,
                name=display_name,  # Use exact name from JSON
                description=description,
                max_contacts=queue_data.get("maxContacts") if queue_data.get("maxContacts", 0) > 0 else None,
                outbound_caller_config=connect.CfnQueue.OutboundCallerConfigProperty(
                    outbound_caller_id_name=outbound_caller_id_name,
                ) if outbound_caller_id_name else None,
            )
            
            # Store the ARN using the queue name as key (both logical and display names)
            self.queue_arns[queue_name] = queue_resource.attr_queue_arn
            if display_name != queue_name:
                self.queue_arns[display_name] = queue_resource.attr_queue_arn
            
            # Also store with logical name if different
            logical_name = queue_data.get("logicalName", "")
            if logical_name and logical_name not in self.queue_arns:
                self.queue_arns[logical_name] = queue_resource.attr_queue_arn
            
            print(f"[QueuesStack] Created queue: {display_name}")

        # Add backwards-compatible aliases for common queue names
        self._add_queue_aliases()

        print(f"[QueuesStack] Total queues: {len(self.queue_arns)}")

    def _load_discovered_queues(self, instance_folder: str) -> Dict[str, Dict[str, Any]]:
        """Load queue definitions from resources/connect/instances/{instance}/queues/."""
        queues_path = os.path.join(RESOURCES_DIR, "connect", "instances", instance_folder, "queues")
        if not os.path.isdir(queues_path):
            print(f"[QueuesStack] No queues directory found at {queues_path}")
            return {}
        
        result = {}
        for fname in os.listdir(queues_path):
            if not fname.lower().endswith(".json"):
                continue
            file_path = os.path.join(queues_path, fname)
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                queue_name = data.get("name", os.path.splitext(fname)[0])
                result[queue_name] = data
            except Exception as e:
                print(f"[QueuesStack] Warning: Failed to load {fname}: {e}")
                continue
        
        return result

    def _resolve_hours_arn(self, hours_name: str, hours_arn_lookup: Dict[str, str]) -> str | None:
        """Resolve an hours name to its ARN."""
        if not hours_name:
            return None
        
        # Try direct key lookup first
        hours_key = HOURS_NAME_TO_KEY.get(hours_name)
        if hours_key and hours_key in hours_arn_lookup:
            return hours_arn_lookup[hours_key]
        
        # Try name-based inference
        lower_name = hours_name.lower()
        
        if "ocio" in lower_name or "sd" in lower_name:
            if "callback" in lower_name:
                arn = hours_arn_lookup.get("ocio_callback") or hours_arn_lookup.get("sd_callback")
            else:
                arn = hours_arn_lookup.get("ocio")
            if arn:
                return arn
        
        if "ccu" in lower_name:
            if "callback" in lower_name:
                arn = hours_arn_lookup.get("ccu_callback")
            else:
                arn = hours_arn_lookup.get("ccu")
            if arn:
                return arn
        
        if "oft" in lower_name or "uproperty" in lower_name:
            if "callback" in lower_name:
                arn = hours_arn_lookup.get("oft_callback")
            else:
                arn = hours_arn_lookup.get("oft")
            if arn:
                return arn
        
        if "difs" in lower_name:
            if "callback" in lower_name:
                arn = hours_arn_lookup.get("difs_callback")
            else:
                arn = hours_arn_lookup.get("difs")
            if arn:
                return arn
        
        return None

    def _add_queue_aliases(self) -> None:
        """Add backwards-compatible aliases for queue names."""
        # Common alias mappings
        aliases = [
            # OFT/CCU aliases
            ("OFT_UnclaimedProperty_CallbackQueue", ["OFT_CCU_CallbackQueue"]),
            ("OFT-UProperty-Callback", ["OFT_UnclaimedProperty_CallbackQueue"]),
            # Service Desk aliases
            ("ServiceDeskDefaultQueue", ["Service Desk Default Queue"]),
            ("BasicQueue", ["User Authentication Queue"]),
        ]
        
        for source, targets in aliases:
            if source in self.queue_arns:
                for target in targets:
                    if target not in self.queue_arns:
                        self.queue_arns[target] = self.queue_arns[source]
