from aws_cdk import (
    Stack,
    aws_dynamodb as dynamodb,
    aws_ssm as ssm,
    aws_kms as kms,
)
import aws_cdk as cdk


class DynamoDbStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        use_kms: bool,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        encryption_kwargs: dict = {}
        if use_kms:
            key = kms.Key.from_key_arn(self, "DdbKmsKey", default_kms_key_arn)
            encryption_kwargs["encryption"] = dynamodb.TableEncryption.CUSTOMER_MANAGED
            encryption_kwargs["encryption_key"] = key
        else:
            # Use AWS-managed encryption when not using customer-managed KMS
            encryption_kwargs["encryption"] = dynamodb.TableEncryption.AWS_MANAGED

        self.table = dynamodb.Table(
            self,
            "FaqContentTable",
            table_name=f"{project}-{environment_name}-faq-content",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
            **encryption_kwargs,
        )

        self.table_name_param = ssm.StringParameter(
            self,
            "FaqContentTableNameParam",
            parameter_name=f"/connect/{project}/{environment_name}/ddb/faq-content/name",
            string_value=self.table.table_name,
        )
        self.table_arn_param = ssm.StringParameter(
            self,
            "FaqContentTableArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/ddb/faq-content/arn",
            string_value=self.table.table_arn,
        )
