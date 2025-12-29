"""
Hours of Operation Stack for Amazon Connect.

Creates hours of operation resources from:
1. Discovered hours in resources/connect/instances/{instance}/hours/
2. Fallback to hardcoded defaults if not found

Instance folder naming: {domain}-aws-{env} (e.g., ocio-aws-test for test, ocio-aws-dev for dev)
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm

try:
    from ..utils.resource_discovery import (
        discover_connect_instances,
        discover_connect_hours,
        get_instance_folder_for_environment,
        RESOURCES_DIR,
    )
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        discover_connect_instances,
        discover_connect_hours,
        get_instance_folder_for_environment,
        RESOURCES_DIR,
    )


def _nyc_schedule(start_hour: int, start_minute: int, end_hour: int, end_minute: int) -> List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty]:
    """Helper to build a Monday–Friday schedule."""
    props: List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty] = []
    for day in ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"):
        props.append(
            connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                day=day,
                start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=start_hour, minutes=start_minute),
                end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=end_hour, minutes=end_minute),
            )
        )
    return props


def _config_from_json(config_list: List[Dict[str, Any]]) -> List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty]:
    """Convert JSON config from exported hours to CDK properties."""
    props = []
    for item in config_list:
        start_time = item.get("startTime", {})
        end_time = item.get("endTime", {})
        props.append(
            connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                day=item.get("day", "MONDAY"),
                start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(
                    hours=start_time.get("hours", 8),
                    minutes=start_time.get("minutes", 0),
                ),
                end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(
                    hours=end_time.get("hours", 17),
                    minutes=end_time.get("minutes", 0),
                ),
            )
        )
    return props


class HoursStack(Stack):
    """
    Creates hours of operation resources for a Connect instance.
    
    Discovers hours from resources/connect/instances/{instance}/hours/ folder
    or falls back to hardcoded defaults based on the hours_whitelist.
    """

    _ALL_KEYS = frozenset({
        "ccu", "ccu_callback",
        "oft", "oft_callback",
        "ocio", "ocio_callback",
        "difs", "difs_callback",
        "sd_callback",
    })
    
    # Mapping from hours file names to keys
    _HOURS_NAME_TO_KEY = {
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

    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        enabled_hours: Iterable[str] | None = None,
        instance_folder: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Determine instance folder based on domain in project name
        if not instance_folder:
            # Extract domain from project (e.g., "ocio-aws-test" -> "ocio")
            domain = project.split("-")[0] if "-" in project else project
            instance_folder = get_instance_folder_for_environment(domain, environment_name)

        # Load discovered hours from resources
        discovered_hours = self._load_discovered_hours(instance_folder)
        print(f"[HoursStack] Discovered hours from {instance_folder}: {list(discovered_hours.keys())}")

        requested_hours = set(enabled_hours if enabled_hours is not None else self._ALL_KEYS)
        unknown = requested_hours - self._ALL_KEYS
        if unknown:
            raise ValueError(f"Unsupported hours keys requested: {', '.join(sorted(unknown))}")

        # Store ARNs directly - no SSM parameters needed
        self.hours_arn_by_key: Dict[str, str] = {}
        self.hours_id_by_key: Dict[str, str] = {}

        def _create_hours(
            *,
            key: str,
            logical_id: str,
            display_name: str,
            config: List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty],
            time_zone: str = "America/New_York",
        ) -> connect.CfnHoursOfOperation:
            resource = connect.CfnHoursOfOperation(
                self,
                logical_id,
                instance_arn=instance_arn,
                name=display_name,
                config=config,
                time_zone=time_zone,
            )
            # Store ARN and ID directly - no SSM parameters
            self.hours_arn_by_key[key] = resource.attr_hours_of_operation_arn
            self.hours_id_by_key[key] = resource.ref
            return resource

        # Default schedule configurations
        default_configs = {
            "ccu": ("CCU-Hours", _nyc_schedule(8, 15, 16, 30)),
            "ccu_callback": ("CCU-Callback-Hours", _nyc_schedule(8, 15, 16, 30)),
            "oft": ("OFT-Hours", _nyc_schedule(8, 0, 16, 30)),
            "oft_callback": ("OFT-Callback-Hours", _nyc_schedule(8, 0, 16, 30)),
            "ocio": ("OCIO-Hours", _nyc_schedule(8, 0, 17, 0)),
            "ocio_callback": ("OCIO-Callback-Hours", _nyc_schedule(8, 0, 17, 0)),
            "difs": ("DIFS-Hours", _nyc_schedule(8, 30, 16, 30)),
            "difs_callback": ("DIFS-Callback-Hours", _nyc_schedule(8, 30, 16, 30)),
            "sd_callback": ("SD-Callback-Hours", _nyc_schedule(8, 0, 17, 0)),
        }

        for key in requested_hours:
            if key not in default_configs:
                continue
            
            display_name, default_config = default_configs[key]
            
            # Check if we have discovered hours for this key
            hours_config = default_config
            time_zone = "America/New_York"
            
            if key in discovered_hours:
                hours_data = discovered_hours[key]
                hours_config = _config_from_json(hours_data.get("config", []))
                time_zone = hours_data.get("timeZone", "America/New_York")
                display_name = hours_data.get("name", display_name)
                print(f"[HoursStack] Using discovered config for {key}: {display_name}")
            
            if hours_config:
                logical_id = f"{key.replace('_', '').title()}Hours"
                # Use original name without project prefix - flows reference hours by their original names
                _create_hours(
                    key=key,
                    logical_id=logical_id,
                    display_name=display_name,
                    config=hours_config,
                    time_zone=time_zone,
                )

    def _load_discovered_hours(self, instance_folder: str) -> Dict[str, Dict[str, Any]]:
        """Load hours definitions from resources/connect/instances/{instance}/hours/."""
        hours_path = os.path.join(RESOURCES_DIR, "connect", "instances", instance_folder, "hours")
        if not os.path.isdir(hours_path):
            return {}
        
        result = {}
        for fname in os.listdir(hours_path):
            if not fname.lower().endswith(".json"):
                continue
            file_path = os.path.join(hours_path, fname)
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                # Map to key based on name
                hours_name = data.get("name", os.path.splitext(fname)[0])
                key = self._HOURS_NAME_TO_KEY.get(hours_name)
                if not key:
                    # Try to infer key from filename
                    lower_name = hours_name.lower()
                    if "ocio" in lower_name or "sd" in lower_name:
                        key = "ocio" if "callback" not in lower_name else "ocio_callback"
                    elif "ccu" in lower_name:
                        key = "ccu" if "callback" not in lower_name else "ccu_callback"
                    elif "oft" in lower_name:
                        key = "oft" if "callback" not in lower_name else "oft_callback"
                    elif "difs" in lower_name:
                        key = "difs" if "callback" not in lower_name else "difs_callback"
                
                if key:
                    result[key] = data
            except Exception:
                continue
        
        return result
