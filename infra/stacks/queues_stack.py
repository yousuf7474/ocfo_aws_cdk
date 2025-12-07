from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Iterable, List, Sequence

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


@dataclass(frozen=True)
class QueueDefinition:
    key: str
    connect_name: str
    ssm_suffix: str
    hours_keys: Sequence[str]
    description: str = ""


QUEUE_DEFINITIONS: Dict[str, QueueDefinition] = {
    "SearchQueue": QueueDefinition("SearchQueue", "OCFO_UP_SearchQueue", "queue/search", ("oft",)),
    "ClaimsPropertyQueue": QueueDefinition("ClaimsPropertyQueue", "OCFO_UP_ClaimsPropertyQueue", "queue/claims-property", ("oft",)),
    "HolderReportQueue": QueueDefinition("HolderReportQueue", "OCFO_UP_HolderReportQueue", "queue/holder-report", ("oft",)),
    "AuditLetterQueue": QueueDefinition("AuditLetterQueue", "OCFO_UP_AuditLetterQueue", "queue/audit-letter", ("oft",)),
    "OtherLettersQueue": QueueDefinition("OtherLettersQueue", "OCFO_UP_OtherLettersQueue", "queue/other-letters", ("oft",)),
    "OFT_UnclaimedProperty_CallbackQueue": QueueDefinition(
        "OFT_UnclaimedProperty_CallbackQueue",
        "OFT_UnclaimedProperty_CallbackQueue",
        "queue/oft-callback",
        ("oft_callback", "oft", "ocio_callback", "ocio"),
    ),
    "CarBootQueue": QueueDefinition("CarBootQueue", "CarBootQueue", "queue/car-boot", ("ccu",)),
    "DMVQueue": QueueDefinition("DMVQueue", "DMVQueue", "queue/dmv", ("ccu",)),
    "OtherQueue": QueueDefinition("OtherQueue", "OtherQueue", "queue/other", ("ccu",)),
    "OCFO_SD_ApplicationRequest": QueueDefinition(
        "OCFO_SD_ApplicationRequest",
        "OCFO_SD_ApplicationRequest",
        "queue/sd/application-request",
        ("ocio",),
    ),
    "OCFO_SD_EquipmentRequest": QueueDefinition(
        "OCFO_SD_EquipmentRequest",
        "OCFO_SD_EquipmentRequest",
        "queue/sd/equipment-request",
        ("ocio",),
    ),
    "OCFO_SD_OtherRequests": QueueDefinition(
        "OCFO_SD_OtherRequests",
        "OCFO_SD_OtherRequests",
        "queue/sd/other-requests",
        ("ocio",),
    ),
    "OCFO_SD_VIPQueue": QueueDefinition(
        "OCFO_SD_VIPQueue",
        "OCFO_SD_VIPQueue",
        "queue/sd/vip",
        ("ocio",),
    ),
    "OCFO_SD_VPNQuery": QueueDefinition(
        "OCFO_SD_VPNQuery",
        "OCFO_SD_VPNQuery",
        "queue/sd/vpn",
        ("ocio",),
    ),
    "OCFO_SD_StatusCheck": QueueDefinition(
        "OCFO_SD_StatusCheck",
        "OCFO_SD_StatusCheck",
        "queue/sd/status-check",
        ("ocio",),
    ),
    "ServiceDeskDefaultQueue": QueueDefinition(
        "ServiceDeskDefaultQueue",
        "OCFO_SD_DefaultQueue",
        "queue/sd/default",
        ("ocio",),
    ),
    "BasicQueue": QueueDefinition(
        "BasicQueue",
        "BasicQueue",
        "queue/basic",
        ("ocio", "ccu", "oft"),
        "General purpose queue used by shared modules",
    ),
    "DIFSGeneralQueue": QueueDefinition(
        "DIFSGeneralQueue",
        "OCFO_DIFS_GeneralQueue",
        "queue/difs/general",
        ("ccu",),
    ),
    "DIFS_CallbackQueue": QueueDefinition(
        "DIFS_CallbackQueue",
        "OCFO_DIFS_CallbackQueue",
        "queue/difs/callback",
        ("ccu", "ccu_callback"),
    ),
}


class QueuesStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        hours_arn_lookup: Dict[str, str],
        queue_whitelist: Iterable[str] | None = None,
        precreated_queue_arns: Dict[str, str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        def _queue_name(base: str) -> str:
            candidate = (base or "").strip()
            if not candidate:
                raise ValueError("Queue name cannot be empty.")
            if len(candidate) > 100:
                raise ValueError(
                    f"Queue name '{candidate}' exceeds the 100 character limit enforced by Amazon Connect."
                )
            if re.search(r"[^A-Za-z0-9 _-]", candidate):
                raise ValueError(
                    f"Queue name '{candidate}' contains unsupported characters. "
                    "Only letters, numbers, spaces, hyphens, and underscores are allowed."
                )
            return candidate

        # Use provided whitelist if it's not None, otherwise default to all queues
        # Note: Empty iterable means "no queues" - don't confuse with None (all queues)
        requested = sorted(queue_whitelist if queue_whitelist is not None else QUEUE_DEFINITIONS.keys())
        missing_defs = [name for name in requested if name not in QUEUE_DEFINITIONS]
        if missing_defs:
            raise ValueError(f"Unknown queue keys requested: {', '.join(sorted(missing_defs))}")

        precreated_queue_arns = precreated_queue_arns or {}

        self.queue_param_names: Dict[str, str] = {
            # In-queue flow reference (always available)
            "OCFOCustomerQueue": f"/connect/{project}/{environment_name}/flow/inqueue",
        }

        created_queue_arns: List[str] = []

        def _resolve_hours(defn: QueueDefinition) -> str:
            for hours_key in defn.hours_keys:
                arn = hours_arn_lookup.get(hours_key)
                if arn:
                    return arn
            raise ValueError(
                f"Queue '{defn.key}' requires one of the hours {defn.hours_keys}, "
                f"but none were provisioned for project '{project}'."
            )

        for queue_key in requested:
            defn = QUEUE_DEFINITIONS[queue_key]
            queue_name = _queue_name(defn.connect_name)
            queue_arn = None
            
            # BasicQueue always exists in Connect instances - must be provided via precreated_queue_arns
            if defn.key == "BasicQueue":
                queue_arn = precreated_queue_arns.get("BasicQueue")
                if not queue_arn:
                    raise ValueError(
                        f"BasicQueue ARN must be provided via environment variable. "
                        f"Set {project.replace('-', '_').upper()}_{environment_name.upper()}_BASIC_QUEUE_ARN "
                        "with the existing BasicQueue ARN from your Connect instance."
                    )
            else:
                # Other queues are created by CDK
                hours_arn = _resolve_hours(defn)
                queue_resource = connect.CfnQueue(
                    self,
                    f"{defn.key.replace(' ', '')}Resource",
                    hours_of_operation_arn=hours_arn,
                    instance_arn=instance_arn,
                    name=queue_name,
                    description=defn.description or f"Queue for {defn.connect_name}",
                )
                queue_arn = queue_resource.attr_queue_arn
            
            created_queue_arns.append(queue_arn)
            param = ssm.StringParameter(
                self,
                f"{defn.key.replace(' ', '')}Param",
                parameter_name=f"/connect/{project}/{environment_name}/{defn.ssm_suffix}",
                string_value=queue_arn,
            )
            self.queue_param_names[defn.key] = param.parameter_name

        if created_queue_arns:
            routing_profile_name = _queue_name("DefaultRoutingProfile")
            routing_profile = connect.CfnRoutingProfile(
                self,
                "DefaultRoutingProfile",
                default_outbound_queue_arn=created_queue_arns[0],
                description="Default routing profile",
                instance_arn=instance_arn,
                media_concurrencies=[
                    connect.CfnRoutingProfile.MediaConcurrencyProperty(channel="VOICE", concurrency=1)
                ],
                name=routing_profile_name,
            )
            routing_profile.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN

        # Backwards-compatible aliases
        if "OFT_UnclaimedProperty_CallbackQueue" in self.queue_param_names:
            self.queue_param_names.setdefault(
                "OFT_CCU_CallbackQueue", self.queue_param_names["OFT_UnclaimedProperty_CallbackQueue"]
            )
        if "ServiceDeskDefaultQueue" in self.queue_param_names:
            self.queue_param_names["Service Desk Default Queue"] = self.queue_param_names["ServiceDeskDefaultQueue"]
        if "BasicQueue" in self.queue_param_names:
            self.queue_param_names["User Authentication Queue"] = self.queue_param_names["BasicQueue"]

