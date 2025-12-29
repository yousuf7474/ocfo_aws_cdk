"""
Routing Profiles Stack for Amazon Connect.

Creates routing profile resources from:
1. Discovered routing profiles in resources/connect/instances/{instance}/routing_profiles/
2. Skips Basic Routing Profile and DefaultRoutingProfile (already exist in Connect instances)

Instance folder naming: {domain}-aws-{env} (e.g., ocio-aws-test for test)
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Sequence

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


# Routing profiles to skip (already exist in Connect instances)
SKIP_ROUTING_PROFILES = frozenset({
    "Basic Routing Profile",
    "Basic_Routing_Profile",
    "DefaultRoutingProfile",
    "Default Routing Profile",
})


class RoutingProfilesStack(Stack):
    """
    Creates routing profile resources for a Connect instance.
    
    Discovers routing profiles from resources/connect/instances/{instance}/routing_profiles/
    and creates them with proper queue associations.
    """
    
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn: str,
        queue_arns: Dict[str, str],
        instance_folder: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = connect_instance_arn

        # Determine instance folder
        if not instance_folder:
            domain = project.split("-")[0] if "-" in project else project
            instance_folder = get_instance_folder_for_environment(domain, environment_name)

        # Load discovered routing profiles
        discovered_profiles = self._load_discovered_routing_profiles(instance_folder)
        print(f"[RoutingProfilesStack] Discovered routing profiles from {instance_folder}: {list(discovered_profiles.keys())}")

        # Store created routing profile ARNs
        self.routing_profile_arns: Dict[str, str] = {}

        # Build queue name to ARN lookup (supports multiple naming conventions)
        queue_arn_lookup = self._build_queue_arn_lookup(queue_arns)

        for profile_name, profile_data in discovered_profiles.items():
            # Skip profiles that already exist
            if profile_name in SKIP_ROUTING_PROFILES:
                print(f"[RoutingProfilesStack] Skipping {profile_name} (pre-existing)")
                continue
            
            logical_name = profile_data.get("logicalName", profile_name)
            if logical_name in SKIP_ROUTING_PROFILES:
                print(f"[RoutingProfilesStack] Skipping {logical_name} (pre-existing)")
                continue

            display_name = profile_data.get("name", profile_name)
            if display_name in SKIP_ROUTING_PROFILES:
                print(f"[RoutingProfilesStack] Skipping {display_name} (pre-existing)")
                continue

            description = profile_data.get("description", f"Routing profile: {display_name}")

            # Get default outbound queue ARN
            default_queue_config = profile_data.get("defaultOutboundQueue", {})
            default_queue_name = default_queue_config.get("name", "")
            
            default_queue_arn = self._resolve_queue_arn(default_queue_name, queue_arn_lookup)
            if not default_queue_arn:
                print(f"[RoutingProfilesStack] Warning: No queue ARN found for '{default_queue_name}' in {profile_name}, using first available queue")
                if queue_arns:
                    default_queue_arn = next(iter(queue_arns.values()))
                else:
                    print(f"[RoutingProfilesStack] Error: No queues available for {profile_name}, skipping")
                    continue

            # Build media concurrencies
            media_concurrencies = self._build_media_concurrencies(profile_data.get("mediaConcurrencies", []))
            if not media_concurrencies:
                # Default to VOICE with concurrency 1
                media_concurrencies = [
                    connect.CfnRoutingProfile.MediaConcurrencyProperty(
                        channel="VOICE",
                        concurrency=1,
                    )
                ]

            # Build queue configs (if any specific queue associations defined)
            queue_configs = self._build_queue_configs(profile_data.get("queueConfigs", []), queue_arn_lookup)

            # Create safe logical ID for CDK
            safe_id = re.sub(r"[^A-Za-z0-9]", "", logical_name)

            # Create the routing profile
            routing_profile = connect.CfnRoutingProfile(
                self,
                f"{safe_id}RP",
                default_outbound_queue_arn=default_queue_arn,
                description=description,
                instance_arn=instance_arn,
                media_concurrencies=media_concurrencies,
                name=display_name,
                queue_configs=queue_configs if queue_configs else None,
            )
            
            # Set deletion policy to retain to avoid issues with existing users
            routing_profile.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN

            self.routing_profile_arns[profile_name] = routing_profile.attr_routing_profile_arn
            print(f"[RoutingProfilesStack] Created routing profile: {display_name}")

    def _load_discovered_routing_profiles(self, instance_folder: str) -> Dict[str, Dict[str, Any]]:
        """Load routing profile definitions from resources/connect/instances/{instance}/routing_profiles/."""
        profiles_path = os.path.join(RESOURCES_DIR, "connect", "instances", instance_folder, "routing_profiles")
        if not os.path.isdir(profiles_path):
            return {}
        
        result = {}
        for fname in os.listdir(profiles_path):
            if not fname.lower().endswith(".json"):
                continue
            file_path = os.path.join(profiles_path, fname)
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                profile_name = data.get("name", os.path.splitext(fname)[0])
                result[profile_name] = data
            except Exception as e:
                print(f"[RoutingProfilesStack] Warning: Failed to load {fname}: {e}")
                continue
        
        return result

    def _build_queue_arn_lookup(self, queue_arns: Dict[str, str]) -> Dict[str, str]:
        """
        Build a lookup table that maps various queue name formats to ARNs.
        
        This handles cases where:
        - Queue JSON has name "OFT-CCU-CarBootQueue"
        - Queue might be stored with key "CarBootQueue" or "OFT-CCU-CarBootQueue"
        """
        lookup = {}
        
        for key, arn in queue_arns.items():
            # Add the exact key
            lookup[key] = arn
            lookup[key.lower()] = arn
            
            # Add without common prefixes
            for prefix in ["OFT-", "OCIO-", "OFOS-", "OFT-CCU-", "OFT-UProperty-", "OCIO-SD-", "OCFO-", "OCFO_"]:
                if key.upper().startswith(prefix.upper()):
                    suffix = key[len(prefix):]
                    lookup[suffix] = arn
                    lookup[suffix.lower()] = arn
            
            # Add variations with underscores/hyphens
            lookup[key.replace("-", "_")] = arn
            lookup[key.replace("_", "-")] = arn
            lookup[key.replace("-", "_").lower()] = arn
            lookup[key.replace("_", "-").lower()] = arn
        
        return lookup

    def _resolve_queue_arn(self, queue_name: str, lookup: Dict[str, str]) -> str | None:
        """Resolve a queue name to its ARN using the lookup table."""
        if not queue_name:
            return None
        
        # Try exact match first
        if queue_name in lookup:
            return lookup[queue_name]
        
        # Try lowercase
        if queue_name.lower() in lookup:
            return lookup[queue_name.lower()]
        
        # Try with common prefix variations
        for prefix in ["", "OFT-", "OCIO-", "OFOS-", "OFT-CCU-", "OFT-UProperty-", "OCIO-SD-", "OCFO-", "OCFO_"]:
            candidate = f"{prefix}{queue_name}"
            if candidate in lookup:
                return lookup[candidate]
            if candidate.lower() in lookup:
                return lookup[candidate.lower()]
        
        # Try without prefix (if queue_name has a prefix)
        for prefix in ["OFT-", "OCIO-", "OFOS-", "OFT-CCU-", "OFT-UProperty-", "OCIO-SD-", "OCFO-", "OCFO_"]:
            if queue_name.upper().startswith(prefix.upper()):
                suffix = queue_name[len(prefix):]
                if suffix in lookup:
                    return lookup[suffix]
                if suffix.lower() in lookup:
                    return lookup[suffix.lower()]
        
        return None

    def _build_media_concurrencies(
        self, 
        concurrencies: List[Dict[str, Any]]
    ) -> List[connect.CfnRoutingProfile.MediaConcurrencyProperty]:
        """Convert JSON media concurrencies to CDK properties."""
        result = []
        for item in concurrencies:
            channel = item.get("channel", "VOICE")
            concurrency = item.get("concurrency", 1)
            
            # Build cross-channel behavior if present
            cross_channel = item.get("crossChannelBehavior")
            cross_channel_prop = None
            if cross_channel:
                cross_channel_prop = connect.CfnRoutingProfile.CrossChannelBehaviorProperty(
                    behavior_type=cross_channel.get("behaviorType", "ROUTE_CURRENT_CHANNEL_ONLY")
                )
            
            result.append(
                connect.CfnRoutingProfile.MediaConcurrencyProperty(
                    channel=channel,
                    concurrency=concurrency,
                    cross_channel_behavior=cross_channel_prop,
                )
            )
        return result

    def _build_queue_configs(
        self,
        queue_configs: List[Dict[str, Any]],
        queue_arn_lookup: Dict[str, str],
    ) -> List[connect.CfnRoutingProfile.RoutingProfileQueueConfigProperty]:
        """Convert JSON queue configs to CDK properties."""
        result = []
        for item in queue_configs:
            queue_ref = item.get("queueReference", {})
            queue_name = queue_ref.get("name", "")
            channel = queue_ref.get("channel", "VOICE")
            
            queue_arn = self._resolve_queue_arn(queue_name, queue_arn_lookup)
            if not queue_arn:
                print(f"[RoutingProfilesStack] Warning: Could not resolve queue '{queue_name}' in queue config")
                continue
            
            delay = item.get("delay", 0)
            priority = item.get("priority", 1)
            
            result.append(
                connect.CfnRoutingProfile.RoutingProfileQueueConfigProperty(
                    delay=delay,
                    priority=priority,
                    queue_reference=connect.CfnRoutingProfile.RoutingProfileQueueReferenceProperty(
                        channel=channel,
                        queue_arn=queue_arn,
                    ),
                )
            )
        return result

