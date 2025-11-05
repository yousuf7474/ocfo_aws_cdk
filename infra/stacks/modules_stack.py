import json
import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm
from typing import Any, Dict
import aws_cdk as cdk


class ModulesStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        broadcast_module_template: Dict[str, Any],
        emergency_module_template: Dict[str, Any],
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Create flow modules from provided JSON templates
        self.broadcast_module = connect.CfnContactFlowModule(
            self, "BroadcastModule",
            instance_arn=instance_arn,
            name=f"{project}-{environment_name}-BroadcastModule",
            description="Broadcast announcements module",
            state="ACTIVE",
            content=json.dumps(broadcast_module_template),
        )

        self.emergency_module = connect.CfnContactFlowModule(
            self, "EmergencyModule",
            instance_arn=instance_arn,
            name=f"{project}-{environment_name}-EmergencyModule",
            description="Emergency / Weather module",
            state="ACTIVE",
            content=json.dumps(emergency_module_template),
        )

        self.broadcast_module_param = ssm.StringParameter(
            self,
            "BroadcastModuleParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/broadcast",
            string_value=self.broadcast_module.attr_contact_flow_module_arn,
        )
        self.broadcast_module_id_param = ssm.StringParameter(
            self,
            "BroadcastModuleIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/broadcast/id",
            string_value=cdk.Fn.select(3, cdk.Fn.split("/", self.broadcast_module.attr_contact_flow_module_arn)),
        )
        self.emergency_module_param = ssm.StringParameter(
            self,
            "EmergencyModuleParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/emergency",
            string_value=self.emergency_module.attr_contact_flow_module_arn,
        )
        self.emergency_module_id_param = ssm.StringParameter(
            self,
            "EmergencyModuleIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/emergency/id",
            string_value=cdk.Fn.select(3, cdk.Fn.split("/", self.emergency_module.attr_contact_flow_module_arn)),
        )


