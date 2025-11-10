from typing import Optional

import aws_cdk as cdk
from aws_cdk import (
    Duration,
    Stack,
    aws_ec2 as ec2,
    aws_iam as iam,
    aws_lambda as _lambda,
    aws_lambda_python_alpha as lambda_python,
    aws_ssm as ssm,
    aws_kms as kms,
    aws_logs as logs,
)
import os


class LambdaStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        dynamodb_table_name_param: str,
        dynamodb_table_arn: str,
        vpc_id: str = "",
        ddb_endpoint: str = "",
        s3_endpoint: str = "",
        use_kms: bool,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Import KMS key for Lambda environment variables only when enabled
        kms_key = None
        if use_kms:
            kms_key = kms.Key.from_key_arn(self, "LambdaEnvKmsKey", default_kms_key_arn)

        # Resolve Connect instance ARN for permission scoping
        connect_instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "ConnectInstanceArnParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Import VPC by lookup using provided VPC ID (if given); otherwise, deploy without VPC
        vpc: Optional[ec2.IVpc] = None
        vpc_subnet_selection: Optional[ec2.SubnetSelection] = None
        if vpc_id:
            vpc = ec2.Vpc.from_lookup(self, "Vpc", vpc_id=vpc_id)
            # Allow choosing subnet type via env SUBNET_TYPE=PRIVATE_WITH_EGRESS|PRIVATE_ISOLATED
            subnet_type_env = os.getenv("SUBNET_TYPE", "PRIVATE_WITH_EGRESS").upper()
            preferred: list[ec2.SubnetType]
            if subnet_type_env in ("ISOLATED", "PRIVATE_ISOLATED"):
                preferred = [ec2.SubnetType.PRIVATE_ISOLATED, ec2.SubnetType.PRIVATE_WITH_EGRESS, ec2.SubnetType.PUBLIC]
            else:
                preferred = [ec2.SubnetType.PRIVATE_WITH_EGRESS, ec2.SubnetType.PRIVATE_ISOLATED, ec2.SubnetType.PUBLIC]

            # Try to select the first available subnet type in preferred order
            for st in preferred:
                try:
                    sel = vpc.select_subnets(subnet_type=st)
                    if sel and getattr(sel, "subnets", None):
                        vpc_subnet_selection = ec2.SubnetSelection(subnet_type=st)
                        break
                except Exception:
                    continue

            # If no compatible subnet type is available, deploy lambda without VPC
            if vpc_subnet_selection is None:
                vpc = None

        # IAM role for Lambda with minimal DynamoDB access
        role = iam.Role(
            self,
            "FaqLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )
        # If running inside a VPC, Lambda needs ENI permissions
        if vpc is not None:
            role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))
        role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "dynamodb:BatchGetItem",
                    "dynamodb:GetItem",
                    "dynamodb:Query",
                    "dynamodb:Scan",
                    "dynamodb:BatchWriteItem",
                    "dynamodb:PutItem",
                    "dynamodb:UpdateItem",
                    "dynamodb:DeleteItem",
                ],
                resources=[dynamodb_table_arn, f"{dynamodb_table_arn}/*"],
            )
        )
        # Demo/data diagnostics permissions removed to enforce least-privilege by default

        env = {
            "TABLE_NAME_PARAM": dynamodb_table_name_param,
        }
        if ddb_endpoint:
            env["DDB_ENDPOINT"] = ddb_endpoint
        if s3_endpoint:
            env["S3_ENDPOINT"] = s3_endpoint

        # Resolve lambda entry relative to infra directory
        lambda_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "faq_content_retrieval")

        skip_docker = os.getenv("SKIP_DOCKER_BUNDLING", "0").lower() in ("1", "true", "yes")

        if skip_docker:
            if use_kms and kms_key is not None:
                self.lambda_fn = _lambda.Function(
                    self,
                    "FaqContentRetrieval",
                    function_name=f"{project}-{environment_name}-faq-content-retrieval-function",
                    code=_lambda.Code.from_asset(lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment=env,
                    environment_encryption=kms_key,
                )
            else:
                self.lambda_fn = _lambda.Function(
                    self,
                    "FaqContentRetrieval",
                    function_name=f"{project}-{environment_name}-faq-content-retrieval-function",
                    code=_lambda.Code.from_asset(lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment=env,
                )
        else:
            if use_kms and kms_key is not None:
                self.lambda_fn = lambda_python.PythonFunction(
                    self,
                    "FaqContentRetrieval",
                    function_name=f"{project}-{environment_name}-faq-content-retrieval-function",
                    entry=lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment=env,
                    environment_encryption=kms_key,
                )
            else:
                self.lambda_fn = lambda_python.PythonFunction(
                    self,
                    "FaqContentRetrieval",
                    function_name=f"{project}-{environment_name}-faq-content-retrieval-function",
                    entry=lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment=env,
                )

        # CloudWatch Logs group for this Lambda (no KMS key)
        logs.LogGroup(
            self,
            "FaqContentRetrievalLogGroup",
            log_group_name=f"/aws/lambda/{self.lambda_fn.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
        )

        # Allow Amazon Connect instance to invoke this Lambda
        self.lambda_fn.add_permission(
            "AllowConnectInvoke",
            principal=iam.ServicePrincipal("connect.amazonaws.com"),
            source_arn=connect_instance_arn,
        )

        # Publish SSM param for Lambda ARN to be injected into flows
        self.lambda_arn_param = ssm.StringParameter(
            self,
            "FaqLambdaArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/lambda/faq-content/arn",
            string_value=self.lambda_fn.function_arn,
        )

        # ---------------- AD Integration API Lambda (used by SD-SelfService and UserAuthentication flows) ----------------
        # This function integrates with Oomnitza/AD per lambda/ad_integration_api/app.py
        ad_lambda_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "ad_integration_api")

        ad_role = iam.Role(
            self,
            "AdIntegrationLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )
        if vpc is not None:
            ad_role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))
        # Allow publishing SMS via SNS (for password reset and verification codes)
        ad_role.add_to_policy(
            iam.PolicyStatement(
                actions=["sns:Publish"],
                resources=["*"],
            )
        )

        if skip_docker:
            if use_kms and kms_key is not None:
                ad_lambda = _lambda.Function(
                    self,
                    "AdIntegrationApi",
                    function_name=f"{project}-{environment_name}-ad-integration-api",
                    code=_lambda.Code.from_asset(ad_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=ad_role,
                    timeout=Duration.seconds(30),
                    environment={
                        "HTTP_TIMEOUT_SECONDS": "8",
                        "DEFAULT_COUNTRY_CODE": "+1",
                    },
                    environment_encryption=kms_key,
                )
            else:
                ad_lambda = _lambda.Function(
                    self,
                    "AdIntegrationApi",
                    function_name=f"{project}-{environment_name}-ad-integration-api",
                    code=_lambda.Code.from_asset(ad_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=ad_role,
                    timeout=Duration.seconds(30),
                    environment={
                        "HTTP_TIMEOUT_SECONDS": "8",
                        "DEFAULT_COUNTRY_CODE": "+1",
                    },
                )
        else:
            if use_kms and kms_key is not None:
                ad_lambda = lambda_python.PythonFunction(
                    self,
                    "AdIntegrationApi",
                    function_name=f"{project}-{environment_name}-ad-integration-api",
                    entry=ad_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=ad_role,
                    timeout=Duration.seconds(30),
                    environment={
                        "HTTP_TIMEOUT_SECONDS": "8",
                        "DEFAULT_COUNTRY_CODE": "+1",
                    },
                    environment_encryption=kms_key,
                )
            else:
                ad_lambda = lambda_python.PythonFunction(
                    self,
                    "AdIntegrationApi",
                    function_name=f"{project}-{environment_name}-ad-integration-api",
                    entry=ad_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=ad_role,
                    timeout=Duration.seconds(30),
                    environment={
                        "HTTP_TIMEOUT_SECONDS": "8",
                        "DEFAULT_COUNTRY_CODE": "+1",
                    },
                )
        logs.LogGroup(
            self,
            "AdIntegrationApiLogGroup",
            log_group_name=f"/aws/lambda/{ad_lambda.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
        )
        ad_lambda.add_permission(
            "AllowConnectInvokeAd",
            principal=iam.ServicePrincipal("connect.amazonaws.com"),
            source_arn=connect_instance_arn,
        )
        self.ad_integration_lambda_param = ssm.StringParameter(
            self,
            "AdIntegrationLambdaArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/lambda/ad-integration/arn",
            string_value=ad_lambda.function_arn,
        )

        # ---------------- VIP Check Lambda (deployed from source folder) ----------------
        vip_lambda_role = iam.Role(
            self,
            "VipCheckLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )
        if vpc is not None:
            vip_lambda_role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))
        # Allow access patterns used by the implementation
        vip_lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "dynamodb:BatchGetItem",
                    "dynamodb:GetItem",
                    "dynamodb:Query",
                    "dynamodb:Scan",
                    "dynamodb:BatchWriteItem",
                    "dynamodb:PutItem",
                    "dynamodb:UpdateItem",
                    "dynamodb:DeleteItem",
                ],
                resources=[dynamodb_table_arn, f"{dynamodb_table_arn}/*"],
            )
        )
        # Demo/data diagnostics permissions removed from VIP Lambda as well

        vip_lambda_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "vip-check-lambda")
        if skip_docker:
            if use_kms and kms_key is not None:
                vip_lambda = _lambda.Function(
                    self,
                    "VipCheckLambda",
                    function_name=f"{project}-{environment_name}-vip-check-lambda",
                    code=_lambda.Code.from_asset(vip_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=vip_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment={
                        "TABLE_NAME_PARAM": dynamodb_table_name_param,
                    },
                    environment_encryption=kms_key,
                )
            else:
                vip_lambda = _lambda.Function(
                    self,
                    "VipCheckLambda",
                    function_name=f"{project}-{environment_name}-vip-check-lambda",
                    code=_lambda.Code.from_asset(vip_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=vip_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment={
                        "TABLE_NAME_PARAM": dynamodb_table_name_param,
                    },
                )
        else:
            if use_kms and kms_key is not None:
                vip_lambda = lambda_python.PythonFunction(
                    self,
                    "VipCheckLambda",
                    function_name=f"{project}-{environment_name}-vip-check-lambda",
                    entry=vip_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=vip_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment={
                        "TABLE_NAME_PARAM": dynamodb_table_name_param,
                    },
                    environment_encryption=kms_key,
                )
            else:
                vip_lambda = lambda_python.PythonFunction(
                    self,
                    "VipCheckLambda",
                    function_name=f"{project}-{environment_name}-vip-check-lambda",
                    entry=vip_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=vip_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment={
                        "TABLE_NAME_PARAM": dynamodb_table_name_param,
                    },
                )
        logs.LogGroup(
            self,
            "VipCheckLambdaLogGroup",
            log_group_name=f"/aws/lambda/{vip_lambda.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
        )
        vip_lambda.add_permission(
            "AllowConnectInvokeVip",
            principal=iam.ServicePrincipal("connect.amazonaws.com"),
            source_arn=connect_instance_arn,
        )
        self.vip_lambda_param = ssm.StringParameter(
            self,
            "VipCheckLambdaArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/lambda/vip-check/arn",
            string_value=vip_lambda.function_arn,
        )

        # ---------------- Zendesk Ticket Status Lambda (from source folder) ----------------
        zendesk_lambda_role = iam.Role(
            self,
            "ZendeskStatusLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )
        if vpc is not None:
            zendesk_lambda_role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))

        zendesk_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "zendesk-ticket-status-check-lambda")
        if skip_docker:
            if use_kms and kms_key is not None:
                zendesk_lambda = _lambda.Function(
                    self,
                    "ZendeskStatusLambda",
                    function_name=f"{project}-{environment_name}-zendesk-ticket-status-check-lambda",
                    code=_lambda.Code.from_asset(zendesk_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=zendesk_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment_encryption=kms_key,
                )
            else:
                zendesk_lambda = _lambda.Function(
                    self,
                    "ZendeskStatusLambda",
                    function_name=f"{project}-{environment_name}-zendesk-ticket-status-check-lambda",
                    code=_lambda.Code.from_asset(zendesk_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=zendesk_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )
        else:
            if use_kms and kms_key is not None:
                zendesk_lambda = lambda_python.PythonFunction(
                    self,
                    "ZendeskStatusLambda",
                    function_name=f"{project}-{environment_name}-zendesk-ticket-status-check-lambda",
                    entry=zendesk_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=zendesk_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment_encryption=kms_key,
                )
            else:
                zendesk_lambda = lambda_python.PythonFunction(
                    self,
                    "ZendeskStatusLambda",
                    function_name=f"{project}-{environment_name}-zendesk-ticket-status-check-lambda",
                    entry=zendesk_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=zendesk_lambda_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )
        logs.LogGroup(
            self,
            "ZendeskStatusLambdaLogGroup",
            log_group_name=f"/aws/lambda/{zendesk_lambda.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
        )
        zendesk_lambda.add_permission(
            "AllowConnectInvokeZendesk",
            principal=iam.ServicePrincipal("connect.amazonaws.com"),
            source_arn=connect_instance_arn,
        )
        self.zendesk_lambda_param = ssm.StringParameter(
            self,
            "ZendeskStatusLambdaArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/lambda/zendesk-status/arn",
            string_value=zendesk_lambda.function_arn,
        )