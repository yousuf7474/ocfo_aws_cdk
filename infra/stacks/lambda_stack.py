from typing import Any, Iterable, Optional

import re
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
        enabled_lambda_names: Iterable[str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        requested_lambdas = set(
            enabled_lambda_names
            or {
                "faq-content-retrieval-function",
                "ad-integration-api",
                "vip-check-lambda",
                "zendesk-ticket-status-check-lambda",
                "ocfo-prompts-lambda",
                "connect-qic-dynamic-agent",
            }
        )

        name_prefix = self._normalize_name_prefix(project, environment_name)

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
        asset_excludes = [
            "*.pyc",
            "__pycache__",
            ".pytest_cache",
            ".venv",
            "venv",
            "tests",
            ".git",
            ".github",
            ".idea",
            ".vscode",
            "dist",
            "build",
        ]

        def _create_lambda(
            *,
            logical_id: str,
            function_name: str,
            entry: str,
            role: iam.IRole,
            handler: str = "app.lambda_handler",
            env: dict[str, str] | None = None,
            timeout_seconds: int = 15,
            needs_vpc: bool = False,
            index: str = "app.py",
        ) -> _lambda.Function:
            common_kwargs: dict[str, Any] = {
                "function_name": function_name,
                "runtime": _lambda.Runtime.PYTHON_3_11,
                "role": role,
                "timeout": Duration.seconds(timeout_seconds),
                "environment": env or {},
            }
            if needs_vpc and vpc is not None:
                common_kwargs["vpc"] = vpc
                common_kwargs["vpc_subnets"] = vpc_subnet_selection
            if use_kms and kms_key is not None:
                common_kwargs["environment_encryption"] = kms_key

            if skip_docker:
                return _lambda.Function(
                    self,
                    logical_id,
                    code=_lambda.Code.from_asset(entry, exclude=asset_excludes),
                    handler=handler,
                    **common_kwargs,
                )
            return lambda_python.PythonFunction(
                self,
                logical_id,
                entry=entry,
                index=index,
                handler="lambda_handler",
                **common_kwargs,
            )

        def _finalize_lambda(logical_id: str, permission_id: str, fn: _lambda.Function) -> None:
            logs.LogGroup(
                self,
                f"{logical_id}LogGroup",
                log_group_name=f"/aws/lambda/{fn.function_name}",
                retention=logs.RetentionDays.ONE_YEAR,
                removal_policy=RemovalPolicy.RETAIN,
            )
            fn.add_permission(
                permission_id,
                principal=iam.ServicePrincipal("connect.amazonaws.com"),
                source_arn=connect_instance_arn,
            )

        def _needs_vpc(explicit: bool) -> bool:
            return explicit and vpc is not None

        if "faq-content-retrieval-function" not in requested_lambdas:
            raise ValueError("faq-content-retrieval-function is required for every project")

        self.lambda_fn = _create_lambda(
            logical_id="FaqContentRetrieval",
            function_name=self._safe_lambda_name(f"{name_prefix}-faq-content-retrieval-function"),
            entry=lambda_entry,
            role=role,
            env=env,
            needs_vpc=_needs_vpc(False),
        )
        _finalize_lambda("FaqContentRetrieval", "AllowConnectInvokeFaq", self.lambda_fn)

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

        self.ad_integration_lambda_param = None
        if "ad-integration-api" in requested_lambdas:
            ad_lambda = _create_lambda(
                logical_id="AdIntegrationApi",
                function_name=self._safe_lambda_name(f"{name_prefix}-ad-integration-api"),
                entry=ad_lambda_entry,
                role=ad_role,
                env={
                    "HTTP_TIMEOUT_SECONDS": "8",
                    "DEFAULT_COUNTRY_CODE": "+1",
                },
                timeout_seconds=30,
                needs_vpc=_needs_vpc(True),
            )
            _finalize_lambda("AdIntegrationApi", "AllowConnectInvokeAd", ad_lambda)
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
        self.vip_lambda_param = None
        if "vip-check-lambda" in requested_lambdas:
            vip_lambda = _create_lambda(
                logical_id="VipCheckLambda",
                function_name=self._safe_lambda_name(f"{name_prefix}-vip-check-lambda"),
                entry=vip_lambda_entry,
                role=vip_lambda_role,
                env={
                    "TABLE_NAME_PARAM": dynamodb_table_name_param,
                },
                needs_vpc=_needs_vpc(False),
            )
            _finalize_lambda("VipCheckLambda", "AllowConnectInvokeVip", vip_lambda)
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
        self.zendesk_lambda_param = None
        if "zendesk-ticket-status-check-lambda" in requested_lambdas:
            zendesk_lambda = _create_lambda(
                logical_id="ZendeskStatusLambda",
                function_name=self._safe_lambda_name(f"{name_prefix}-zendesk-ticket-status-check-lambda"),
                entry=zendesk_entry,
                role=zendesk_lambda_role,
                needs_vpc=_needs_vpc(False),
            )
            _finalize_lambda("ZendeskStatusLambda", "AllowConnectInvokeZendesk", zendesk_lambda)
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

        if "ocfo-prompts-lambda" not in requested_lambdas:
            raise ValueError("ocfo-prompts-lambda is required for every project")

        prompts_lambda = _create_lambda(
            logical_id="PromptsLambda",
            function_name=self._safe_lambda_name(f"{name_prefix}-ocfo-prompts-lambda"),
            entry=prompts_lambda_entry,
            role=prompts_role,
            needs_vpc=_needs_vpc(False),
        )
        _finalize_lambda("PromptsLambda", "AllowConnectInvokePrompts", prompts_lambda)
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

        self.qic_lambda_param = None
        if "connect-qic-dynamic-agent" in requested_lambdas:
            qic_lambda = _create_lambda(
                logical_id="QicDynamicAgentLambda",
                function_name=self._safe_lambda_name(f"{name_prefix}-connect-qic-dynamic-agent"),
                entry=qic_lambda_entry,
                role=qic_role,
                needs_vpc=_needs_vpc(True),
            )
            _finalize_lambda("QicDynamicAgentLambda", "AllowConnectInvokeQic", qic_lambda)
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
            "ocfo-prompts-lambda": self.prompts_lambda_param,
        }
        if self.ad_integration_lambda_param:
            self.lambda_params_by_name["ad-integration-api"] = self.ad_integration_lambda_param
        if self.vip_lambda_param:
            self.lambda_params_by_name["vip-check-lambda"] = self.vip_lambda_param
        if self.zendesk_lambda_param:
            self.lambda_params_by_name["zendesk-ticket-status-check-lambda"] = self.zendesk_lambda_param
        if self.qic_lambda_param:
            self.lambda_params_by_name["connect-qic-dynamic-agent"] = self.qic_lambda_param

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
                desired_function_name = f"{name_prefix}-{base_name}"
                safe_function_name = self._safe_lambda_name(desired_function_name)
                logical_id = f"{base_name.replace('-', '').capitalize()}Fn"
                add_lambda = _create_lambda(
                    logical_id=logical_id,
                    function_name=safe_function_name,
                    entry=entry_dir,
                    role=add_role,
                    needs_vpc=_needs_vpc(False),
                )
                permission_suffix = f"AllowConnectInvoke{base_name.replace('-', '').capitalize()}"
                _finalize_lambda(logical_id, permission_suffix, add_lambda)

                # SSM param for this function
                param = ssm.StringParameter(
                    self,
                    f"{base_name.replace('-', '').capitalize()}ArnParam",
                    parameter_name=f"/connect/{project}/{environment_name}/lambda/{base_name}/arn",
                    string_value=add_lambda.function_arn,
                )
                self.lambda_params_by_name[base_name] = param
                created_names.add(base_name)

    @classmethod
    def _normalize_name_prefix(cls, project: str, environment_name: str) -> str:
        return cls._sanitize_lambda_component(f"{project}-{environment_name}")

    @staticmethod
    def _sanitize_lambda_component(value: str) -> str:
        sanitized = re.sub(r"[^A-Za-z0-9-_]", "-", value or "")
        sanitized = re.sub(r"-{2,}", "-", sanitized).strip("-")
        if not sanitized:
            sanitized = "lambda"
        if not sanitized[0].isalpha():
            sanitized = f"l{sanitized}"
        return sanitized

    @classmethod
    def _safe_lambda_name(cls, raw: str) -> str:
        base = cls._sanitize_lambda_component(raw)
        if len(base) <= 64:
            return base
        suffix = hashlib.sha1(base.encode()).hexdigest()[:6]
        return f"{base[:64 - 7]}-{suffix}"