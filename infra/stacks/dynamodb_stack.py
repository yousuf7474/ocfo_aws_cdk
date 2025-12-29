"""
DynamoDB Stack for FAQ content and other data storage.

Creates:
- FAQ content table with pk/sk schema
- SSM parameters for table name and ARN

All SSM parameters are created during stack deployment and can be
referenced by other stacks using dynamic references.
"""
from aws_cdk import (
    Stack,
    aws_dynamodb as dynamodb,
    aws_ssm as ssm,
    aws_kms as kms,
)
import aws_cdk as cdk


class DynamoDbStack(Stack):
    """
    Creates DynamoDB tables for Connect-related data storage.
    
    Outputs:
    - table: The main FAQ content table
    - table_name_param: SSM parameter with table name
    - table_arn_param: SSM parameter with table ARN
    """
    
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

        self._project = project
        self._environment_name = environment_name

        encryption_kwargs: dict = {}
        if use_kms and default_kms_key_arn:
            key = kms.Key.from_key_arn(self, "DdbKmsKey", default_kms_key_arn)
            encryption_kwargs["encryption"] = dynamodb.TableEncryption.CUSTOMER_MANAGED
            encryption_kwargs["encryption_key"] = key
        else:
            # Use AWS-managed encryption when not using customer-managed KMS
            encryption_kwargs["encryption"] = dynamodb.TableEncryption.AWS_MANAGED

        # Create the main FAQ content table
        table_name = f"{project}-{environment_name}-faq-content"
        self.table = dynamodb.Table(
            self,
            "FaqContentTable",
            table_name=table_name,
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
            **encryption_kwargs,
        )

        # Create SSM parameters for table reference
        # These are used by Lambda functions and other stacks
        self.table_name_param = ssm.StringParameter(
            self,
            "FaqContentTableNameParam",
            parameter_name=f"/connect/{project}/{environment_name}/ddb/faq-content/name",
            string_value=self.table.table_name,
            description=f"DynamoDB table name for FAQ content ({project}/{environment_name})",
        )
        
        self.table_arn_param = ssm.StringParameter(
            self,
            "FaqContentTableArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/ddb/faq-content/arn",
            string_value=self.table.table_arn,
            description=f"DynamoDB table ARN for FAQ content ({project}/{environment_name})",
        )
        
        # Also create a parameter matching the format in arn_ssm_mappings.json
        # This ensures consistency with existing infrastructure
        ssm.StringParameter(
            self,
            "FaqContentTableArnMappingParam",
            parameter_name=f"/connect/{project}/{environment_name}/dynamodb/{table_name}/arn",
            string_value=self.table.table_arn,
            description=f"DynamoDB table ARN (alternate path format)",
        )
