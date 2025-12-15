import aws_cdk as cdk
from aws_cdk import Stage

from .core_stack import CoreStack


class DeployStage(Stage):
    def __init__(
        self,
        scope: cdk.App,
        id: str,
        *,
        project: str,
        environment_name: str,
        stack_name_prefix: str,
        use_kms: bool,
        retain_connect_instance: bool,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        stack_prefix = stack_name_prefix

        # Deploy only the core stack for the pipeline stage.
        CoreStack(
            self,
            f"{stack_prefix}-core",
            stack_name=f"{stack_prefix}-core",
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            retain_connect_instance=retain_connect_instance,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )


