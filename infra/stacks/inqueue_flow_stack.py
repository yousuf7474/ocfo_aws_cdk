import json
import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


class InQueueFlowStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Minimal in-queue flow that plays position and holds the caller
        content = json.dumps({
            "Version": "2019-10-30",
            "StartAction": "a",
            "Actions": [
                {"Identifier": "a", "Type": "MessageParticipant", "Parameters": {"Text": "Thank you for waiting."}, "Transitions": {"NextAction": "b", "Errors": [{"NextAction": "b", "ErrorType": "NoMatchingError"}]}},
                {"Identifier": "b", "Type": "DisconnectParticipant", "Parameters": {}, "Transitions": {}}
            ],
        })

        inqueue_flow = connect.CfnContactFlow(
            self,
            "InQueueFlow",
            instance_arn=instance_arn,
            name=f"{project}-{environment_name}-InQueue",
            description="In-Queue flow for event hooks",
            state="ACTIVE",
            type="CUSTOMER_QUEUE",
            content=content,
        )

        self.inqueue_flow_param = ssm.StringParameter(
            self,
            "InQueueFlowParam",
            parameter_name=f"/connect/{project}/{environment_name}/flow/inqueue",
            string_value=inqueue_flow.attr_contact_flow_arn,
        )


