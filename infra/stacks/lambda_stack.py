from typing import Optional

import aws_cdk as cdk
from aws_cdk import (
    Duration,
    RemovalPolicy,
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
import hashlib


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
        additional_function_names: list[str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Import/create KMS key for Lambda environment variables only when enabled.
        # The default KMS key ARN provided by the deployment (Account A) cannot be
        # used by this account's CloudFormation execution role to call kms:Encrypt
        # (Lambda encrypts environment variables during creation). Since we cannot
        # modify Account A's key policy, provision a local CMK when the provided
        # ARN points to a different account.
        kms_key: kms.IKey | None = None
        if use_kms:
            def _arn_account(arn: str) -> str:
                try:
                    return arn.split(":")[4]
                except Exception:
                    return ""

            if default_kms_key_arn and _arn_account(default_kms_key_arn) == self.account:
                kms_key = kms.Key.from_key_arn(self, "LambdaEnvKmsKey", default_kms_key_arn)
            else:
                kms_key = kms.Key(
                    self,
                    "LambdaEnvLocalKmsKey",
                    description="Local CMK for Lambda environment variable encryption",
                    enable_key_rotation=True,
                    removal_policy=RemovalPolicy.RETAIN,
                )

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
        # Set removal policy to RETAIN to prevent deletion hangs
        logs.LogGroup(
            self,
            "FaqContentRetrievalLogGroup",
            log_group_name=f"/aws/lambda/{self.lambda_fn.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
            removal_policy=RemovalPolicy.RETAIN,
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
            removal_policy=RemovalPolicy.RETAIN,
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
            removal_policy=RemovalPolicy.RETAIN,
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
            removal_policy=RemovalPolicy.RETAIN,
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

        # ---------------- Prompts Lambda (ocfo-prompts-lambda) ----------------
        # Used by GreetingModule to retrieve dynamic greeting prompts
        prompts_lambda_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "ocfo-prompts-lambda")
        prompts_role = iam.Role(
            self,
            "PromptsLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )
        if vpc is not None:
            prompts_role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))

        if skip_docker:
            if use_kms and kms_key is not None:
                prompts_lambda = _lambda.Function(
                    self,
                    "PromptsLambda",
                    function_name=f"{project}-{environment_name}-ocfo-prompts-lambda",
                    code=_lambda.Code.from_asset(prompts_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=prompts_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment_encryption=kms_key,
                )
            else:
                prompts_lambda = _lambda.Function(
                    self,
                    "PromptsLambda",
                    function_name=f"{project}-{environment_name}-ocfo-prompts-lambda",
                    code=_lambda.Code.from_asset(prompts_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=prompts_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )
        else:
            if use_kms and kms_key is not None:
                prompts_lambda = lambda_python.PythonFunction(
                    self,
                    "PromptsLambda",
                    function_name=f"{project}-{environment_name}-ocfo-prompts-lambda",
                    entry=prompts_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=prompts_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment_encryption=kms_key,
                )
            else:
                prompts_lambda = lambda_python.PythonFunction(
                    self,
                    "PromptsLambda",
                    function_name=f"{project}-{environment_name}-ocfo-prompts-lambda",
                    entry=prompts_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=prompts_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )
        logs.LogGroup(
            self,
            "PromptsLambdaLogGroup",
            log_group_name=f"/aws/lambda/{prompts_lambda.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
            removal_policy=RemovalPolicy.RETAIN,
        )
        prompts_lambda.add_permission(
            "AllowConnectInvokePrompts",
            principal=iam.ServicePrincipal("connect.amazonaws.com"),
            source_arn=connect_instance_arn,
        )
        self.prompts_lambda_param = ssm.StringParameter(
            self,
            "PromptsLambdaArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/lambda/ocfo-prompts/arn",
            string_value=prompts_lambda.function_arn,
        )

        # ---------------- QIC Dynamic Agent Lambda (connect-qic-dynamic-agent) ----------------
        # Used by Service Desk flow for intent classification
        qic_lambda_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "connect-qic-dynamic-agent")
        qic_role = iam.Role(
            self,
            "QicDynamicAgentLambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )
        if vpc is not None:
            qic_role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))

        if skip_docker:
            if use_kms and kms_key is not None:
                qic_lambda = _lambda.Function(
                    self,
                    "QicDynamicAgentLambda",
                    function_name=f"{project}-{environment_name}-connect-qic-dynamic-agent",
                    code=_lambda.Code.from_asset(qic_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=qic_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment_encryption=kms_key,
                )
            else:
                qic_lambda = _lambda.Function(
                    self,
                    "QicDynamicAgentLambda",
                    function_name=f"{project}-{environment_name}-connect-qic-dynamic-agent",
                    code=_lambda.Code.from_asset(qic_lambda_entry),
                    handler="app.lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=qic_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )
        else:
            if use_kms and kms_key is not None:
                qic_lambda = lambda_python.PythonFunction(
                    self,
                    "QicDynamicAgentLambda",
                    function_name=f"{project}-{environment_name}-connect-qic-dynamic-agent",
                    entry=qic_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=qic_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                    environment_encryption=kms_key,
                )
            else:
                qic_lambda = lambda_python.PythonFunction(
                    self,
                    "QicDynamicAgentLambda",
                    function_name=f"{project}-{environment_name}-connect-qic-dynamic-agent",
                    entry=qic_lambda_entry,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=qic_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )
        logs.LogGroup(
            self,
            "QicDynamicAgentLambdaLogGroup",
            log_group_name=f"/aws/lambda/{qic_lambda.function_name}",
            retention=logs.RetentionDays.ONE_YEAR,
            removal_policy=RemovalPolicy.RETAIN,
        )
        qic_lambda.add_permission(
            "AllowConnectInvokeQic",
            principal=iam.ServicePrincipal("connect.amazonaws.com"),
            source_arn=connect_instance_arn,
        )
        self.qic_lambda_param = ssm.StringParameter(
            self,
            "QicDynamicAgentLambdaArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/lambda/qic-dynamic-agent/arn",
            string_value=qic_lambda.function_arn,
        )

        # ---------------- Additional discovered Lambda functions ----------------
        # Create simple "hello world" functions for any additional names discovered
        # and publish their ARNs to SSM for flow injection.
        self.lambda_params_by_name: dict[str, ssm.StringParameter] = {
            "faq-content-retrieval-function": self.lambda_arn_param,
            "ad-integration-api": self.ad_integration_lambda_param,
            "vip-check-lambda": self.vip_lambda_param,
            "zendesk-ticket-status-check-lambda": self.zendesk_lambda_param,
            "ocfo-prompts-lambda": self.prompts_lambda_param,
            "connect-qic-dynamic-agent": self.qic_lambda_param,
        }

        created_names: set[str] = set(self.lambda_params_by_name.keys())
        if additional_function_names:
            for base_name in additional_function_names:
                # Skip if already created above
                if base_name in created_names:
                    continue

                # Try to find a matching source folder under lambda/<name>, otherwise fallback to samples
                custom_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", base_name)
                fallback_entry = os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "_samples", "hello")
                entry_dir = custom_entry if os.path.isdir(custom_entry) else fallback_entry

                # Role
                add_role = iam.Role(
                    self,
                    f"{base_name.replace('-', '').capitalize()}Role",
                    assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
                    managed_policies=[
                        iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                    ],
                )
                if vpc is not None:
                    add_role.add_managed_policy(iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"))

                # Create function
                def _safe_lambda_name(full: str) -> str:
                    if len(full) <= 64:
                        return full
                    # Keep a prefix and add a short hash suffix to preserve uniqueness
                    suffix = hashlib.sha1(full.encode()).hexdigest()[:6]
                    return f"{full[:64 - 7]}-{suffix}"

                desired_function_name = f"{project}-{environment_name}-{base_name}"
                safe_function_name = _safe_lambda_name(desired_function_name)
                add_lambda = lambda_python.PythonFunction(
                    self,
                    f"{base_name.replace('-', '').capitalize()}Fn",
                    function_name=safe_function_name,
                    entry=entry_dir,
                    index="app.py",
                    handler="lambda_handler",
                    runtime=_lambda.Runtime.PYTHON_3_11,
                    role=add_role,
                    timeout=Duration.seconds(15),
                    vpc=vpc,
                    vpc_subnets=vpc_subnet_selection,
                )

                # Allow Connect invoke
                add_lambda.add_permission(
                    f"AllowConnectInvoke{base_name.replace('-', '').capitalize()}",
                    principal=iam.ServicePrincipal("connect.amazonaws.com"),
                    source_arn=connect_instance_arn,
                )

                # Logs
                # Set removal policy to RETAIN to prevent deletion hangs
                logs.LogGroup(
                    self,
                    f"{base_name.replace('-', '').capitalize()}LogGroup",
                    log_group_name=f"/aws/lambda/{add_lambda.function_name}",
                    retention=logs.RetentionDays.ONE_YEAR,
                    removal_policy=RemovalPolicy.RETAIN,
                )

                # SSM param for this function
                param = ssm.StringParameter(
                    self,
                    f"{base_name.replace('-', '').capitalize()}ArnParam",
                    parameter_name=f"/connect/{project}/{environment_name}/lambda/{base_name}/arn",
                    string_value=add_lambda.function_arn,
                )
                self.lambda_params_by_name[base_name] = param
                created_names.add(base_name)