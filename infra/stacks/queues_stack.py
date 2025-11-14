from typing import Dict

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


class QueuesStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        ccu_hours_of_operation_arn: str,
        oft_hours_of_operation_arn: str,
        ocio_hours_of_operation_arn: str,
        oft_callback_hours_of_operation_arn: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Hours of operation ARN is passed directly from the Hours stack to
        # avoid any SSM lookups during the Prepare phase

        def queue(name: str, hours_arn: str) -> connect.CfnQueue:
            return connect.CfnQueue(
                self,
                name.replace(" ", "") + "Queue",
                hours_of_operation_arn=hours_arn,
                instance_arn=instance_arn,
                name=f"{project}-{environment_name}-{name}",
                description=f"Queue for {name}",
            )

        # Queues inferred from flows
        search_q = queue("OCFO_UP_SearchQueue", oft_hours_of_operation_arn)
        claims_property_q = queue("OCFO_UP_ClaimsPropertyQueue", oft_hours_of_operation_arn)
        holder_report_q = queue("OCFO_UP_HolderReportQueue", oft_hours_of_operation_arn)
        audit_letter_q = queue("OCFO_UP_AuditLetterQueue", oft_hours_of_operation_arn)
        other_letters_q = queue("OCFO_UP_OtherLettersQueue", oft_hours_of_operation_arn)

        # OFT Callback Queue (uses callback hours if provided, otherwise uses regular OFT hours)
        oft_callback_hours_arn = oft_callback_hours_of_operation_arn or oft_hours_of_operation_arn
        oft_callback_q = queue("OFT_UnclaimedProperty_CallbackQueue", oft_callback_hours_arn)

        car_boot_q = queue("CarBootQueue", ccu_hours_of_operation_arn)
        dmv_q = queue("DMVQueue", ccu_hours_of_operation_arn)
        harris_q = queue("HarrisQueue", ccu_hours_of_operation_arn)
        other_q = queue("OtherQueue", ccu_hours_of_operation_arn)

        # Service Desk queues (OCIO)
        sd_application_q = queue("OCFO_SD_ApplicationRequest", ocio_hours_of_operation_arn)
        sd_equipment_q = queue("OCFO_SD_EquipmentRequest", ocio_hours_of_operation_arn)
        sd_other_q = queue("OCFO_SD_OtherRequests", ocio_hours_of_operation_arn)
        sd_vip_q = queue("OCFO_SD_VIPQueue", ocio_hours_of_operation_arn)
        sd_vpn_q = queue("OCFO_SD_VPNQuery", ocio_hours_of_operation_arn)
        sd_status_q = queue("OCFO_SD_StatusCheck", ocio_hours_of_operation_arn)

        # BasicQueue (used by UserAuthentication module)
        basic_q = queue("BasicQueue", ocio_hours_of_operation_arn)

        # Routing profile (basic default) — set a queue as default outbound
        # Note: Routing profiles must be deleted before queues to prevent deletion hangs
        # Set deletion policy to RETAIN to prevent accidental deletion
        routing_profile = connect.CfnRoutingProfile(
            self,
            "DefaultRoutingProfile",
            default_outbound_queue_arn=search_q.attr_queue_arn,
            description="Default routing profile",
            instance_arn=instance_arn,
            media_concurrencies=[
                connect.CfnRoutingProfile.MediaConcurrencyProperty(channel="VOICE", concurrency=1)
            ],
            name=f"{project}-{environment_name}-routing",
        )
        # Prevent deletion hangs - routing profiles must be manually cleaned up before queues
        routing_profile.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN

        # Publish SSM parameter names mapping used by contact flows
        self.queue_param_names: Dict[str, str] = {
            "SearchQueue": ssm.StringParameter(
                self,
                "SearchQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/search",
                string_value=search_q.attr_queue_arn,
            ).parameter_name,
            "ClaimsPropertyQueue": ssm.StringParameter(
                self,
                "ClaimsPropertyQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/claims-property",
                string_value=claims_property_q.attr_queue_arn,
            ).parameter_name,
            "HolderReportQueue": ssm.StringParameter(
                self,
                "HolderReportQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/holder-report",
                string_value=holder_report_q.attr_queue_arn,
            ).parameter_name,
            "AuditLetterQueue": ssm.StringParameter(
                self,
                "AuditLetterQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/audit-letter",
                string_value=audit_letter_q.attr_queue_arn,
            ).parameter_name,
            "OtherLettersQueue": ssm.StringParameter(
                self,
                "OtherLettersQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/other-letters",
                string_value=other_letters_q.attr_queue_arn,
            ).parameter_name,
            "CarBootQueue": ssm.StringParameter(
                self,
                "CarBootQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/car-boot",
                string_value=car_boot_q.attr_queue_arn,
            ).parameter_name,
            "DMVQueue": ssm.StringParameter(
                self,
                "DMVQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/dmv",
                string_value=dmv_q.attr_queue_arn,
            ).parameter_name,
            "HarrisQueue": ssm.StringParameter(
                self,
                "HarrisQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/harris",
                string_value=harris_q.attr_queue_arn,
            ).parameter_name,
            "OtherQueue": ssm.StringParameter(
                self,
                "OtherQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/other",
                string_value=other_q.attr_queue_arn,
            ).parameter_name,
            # In-queue flow target for event hooks — reference the parameter name
            # only; the actual parameter is created in the InQueue stack
            "OCFOCustomerQueue": f"/connect/{project}/{environment_name}/flow/inqueue",
            # Service Desk queue params (used by OCFO_OCIO_Service Desk_Flow)
            "OCFO_SD_ApplicationRequest": ssm.StringParameter(
                self,
                "SdApplicationQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/sd/application-request",
                string_value=sd_application_q.attr_queue_arn,
            ).parameter_name,
            "OCFO_SD_EquipmentRequest": ssm.StringParameter(
                self,
                "SdEquipmentQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/sd/equipment-request",
                string_value=sd_equipment_q.attr_queue_arn,
            ).parameter_name,
            "OCFO_SD_OtherRequests": ssm.StringParameter(
                self,
                "SdOtherRequestsQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/sd/other-requests",
                string_value=sd_other_q.attr_queue_arn,
            ).parameter_name,
            "OCFO_SD_VIPQueue": ssm.StringParameter(
                self,
                "SdVipQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/sd/vip",
                string_value=sd_vip_q.attr_queue_arn,
            ).parameter_name,
            "OCFO_SD_VPNQuery": ssm.StringParameter(
                self,
                "SdVpnQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/sd/vpn",
                string_value=sd_vpn_q.attr_queue_arn,
            ).parameter_name,
            "OCFO_SD_StatusCheck": ssm.StringParameter(
                self,
                "SdStatusCheckQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/sd/status-check",
                string_value=sd_status_q.attr_queue_arn,
            ).parameter_name,
            "BasicQueue": ssm.StringParameter(
                self,
                "BasicQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/basic",
                string_value=basic_q.attr_queue_arn,
            ).parameter_name,
            "OFT_UnclaimedProperty_CallbackQueue": ssm.StringParameter(
                self,
                "OftCallbackQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/queue/oft-callback",
                string_value=oft_callback_q.attr_queue_arn,
            ).parameter_name,
        }


