"""
Lambda Stack for deploying Lambda functions for Connect integration.

Discovers Lambda functions from:
1. resources/lambdas folder (pre-exported functions with source code)
2. Known Lambda functions defined in lambda/

Creates SSM parameters for each Lambda ARN to be referenced by flows.
Uses arn_ssm_mappings.json for SSM parameter naming consistency.
"""
from typing import Any, Dict, Iterable, Optional

import re
import os
import hashlib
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

try:
    from ..utils.resource_discovery import (
        discover_lambdas,
        load_arn_ssm_mappings,
        LambdaDefinition,
    )
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        discover_lambdas,
        load_arn_ssm_mappings,
        LambdaDefinition,
    )


class LambdaStack(Stack):
    """
    Creates Lambda functions for Connect integration.
    
    Discovers functions from resources/lambdas and creates them with proper
    IAM roles, VPC configuration (if needed), and SSM parameters.
    """
    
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

        self._project = project
        self._environment_name = environment_name
        
        # Load ARN to SSM mappings for consistent parameter naming
        self._arn_ssm_mappings = load_arn_ssm_mappings()
        
        # Determine which lambdas to deploy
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
        if use_kms and default_kms_key_arn:
            kms_key = kms.Key.from_key_arn(self, "LambdaEnvKmsKey", default_kms_key_arn)

        # Resolve Connect instance ARN for permission scoping
        connect_instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "ConnectInstanceArnParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Import VPC by lookup using provided VPC ID (if given)
        vpc: Optional[ec2.IVpc] = None
        vpc_subnet_selection: Optional[ec2.SubnetSelection] = None
        if vpc_id:
            vpc = ec2.Vpc.from_lookup(self, "Vpc", vpc_id=vpc_id)
            subnet_type_env = os.getenv("SUBNET_TYPE", "PRIVATE_WITH_EGRESS").upper()
            preferred: list[ec2.SubnetType]
            if subnet_type_env in ("ISOLATED", "PRIVATE_ISOLATED"):
                preferred = [ec2.SubnetType.PRIVATE_ISOLATED, ec2.SubnetType.PRIVATE_WITH_EGRESS, ec2.SubnetType.PUBLIC]
            else:
                preferred = [ec2.SubnetType.PRIVATE_WITH_EGRESS, ec2.SubnetType.PRIVATE_ISOLATED, ec2.SubnetType.PUBLIC]

            for st in preferred:
                try:
                    sel = vpc.select_subnets(subnet_type=st)
                    if sel and getattr(sel, "subnets", None):
                        vpc_subnet_selection = ec2.SubnetSelection(subnet_type=st)
                        break
                except Exception:
                    continue

            if vpc_subnet_selection is None:
                vpc = None

        # Base environment variables for lambdas
        base_env = {
            "TABLE_NAME_PARAM": dynamodb_table_name_param,
        }
        if ddb_endpoint:
            base_env["DDB_ENDPOINT"] = ddb_endpoint
        if s3_endpoint:
            base_env["S3_ENDPOINT"] = s3_endpoint

        skip_docker = os.getenv("SKIP_DOCKER_BUNDLING", "0").lower() in ("1", "true", "yes")
        asset_excludes = [
            "*.pyc", "__pycache__", ".pytest_cache", ".venv", "venv",
            "tests", ".git", ".github", ".idea", ".vscode", "dist", "build",
        ]

        # Storage for lambda params and ARNs
        self.lambda_params_by_name: Dict[str, ssm.StringParameter] = {}
        self.lambda_arns_by_name: Dict[str, str] = {}
        
        # Create base role for DynamoDB access
        def _create_base_role(logical_id: str, needs_vpc: bool) -> iam.Role:
            role = iam.Role(
                self,
                logical_id,
                assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
                managed_policies=[
                    iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                ],
            )
            if needs_vpc and vpc is not None:
                role.add_managed_policy(
                    iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole")
                )
            # Grant DynamoDB access
            role.add_to_policy(
                iam.PolicyStatement(
                    actions=[
                        "dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:Query", "dynamodb:Scan",
                        "dynamodb:BatchWriteItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem",
                    ],
                    resources=[dynamodb_table_arn, f"{dynamodb_table_arn}/*"],
                )
            )
            return role

        def _create_lambda(
            *,
            logical_id: str,
            function_name: str,
            entry: str,
            role: iam.IRole,
            handler: str | None = None,
            env: dict[str, str] | None = None,
            timeout_seconds: int = 30,
            memory_size: int = 128,
            needs_vpc: bool = False,
            runtime_str: str = "python3.11",
        ) -> _lambda.Function:
            # Auto-detect handler file if handler not explicitly provided
            if handler is None:
                app_py_path = os.path.join(entry, "app.py")
                lambda_function_py_path = os.path.join(entry, "lambda_function.py")
                
                if os.path.isfile(app_py_path):
                    handler = "app.lambda_handler"
                elif os.path.isfile(lambda_function_py_path):
                    handler = "lambda_function.lambda_handler"
                else:
                    # Default fallback
                    handler = "lambda_function.lambda_handler"
            
            # Determine runtime
            if "3.12" in runtime_str:
                runtime = _lambda.Runtime.PYTHON_3_12
            elif "3.11" in runtime_str:
                runtime = _lambda.Runtime.PYTHON_3_11
            else:
                runtime = _lambda.Runtime.PYTHON_3_11
            
            common_kwargs: dict[str, Any] = {
                "function_name": function_name,
                "runtime": runtime,
                "role": role,
                "timeout": Duration.seconds(min(timeout_seconds, 900)),
                "memory_size": memory_size,
                "environment": env or {},
            }
            if needs_vpc and vpc is not None:
                common_kwargs["vpc"] = vpc
                common_kwargs["vpc_subnets"] = vpc_subnet_selection
            if use_kms and kms_key is not None:
                common_kwargs["environment_encryption"] = kms_key

            if skip_docker or not os.path.isfile(os.path.join(entry, "requirements.txt")):
                return _lambda.Function(
                    self,
                    logical_id,
                    code=_lambda.Code.from_asset(entry, exclude=asset_excludes),
                    handler=handler,
                    **common_kwargs,
                )
            
            # For PythonFunction, extract index file and handler function name
            if "." in handler:
                index_file = handler.rsplit(".", 1)[0] + ".py"
                handler_func = handler.rsplit(".", 1)[-1]
            else:
                index_file = "lambda_function.py"
                handler_func = handler
            
            return lambda_python.PythonFunction(
                self,
                logical_id,
                entry=entry,
                index=index_file,
                handler=handler_func,
                **common_kwargs,
            )

        def _finalize_lambda(logical_id: str, fn: _lambda.Function, ssm_param_name: str, base_name: str) -> ssm.StringParameter:
            logs.LogGroup(
                self,
                f"{logical_id}LogGroup",
                log_group_name=f"/aws/lambda/{fn.function_name}",
                retention=logs.RetentionDays.ONE_YEAR,
                removal_policy=RemovalPolicy.RETAIN,
            )
            fn.add_permission(
                f"{logical_id}ConnectPermission",
                principal=iam.ServicePrincipal("connect.amazonaws.com"),
                source_arn=connect_instance_arn,
            )
            # Store ARN directly for cross-stack references
            self.lambda_arns_by_name[base_name] = fn.function_arn
            # Also create SSM parameter for reference
            param = ssm.StringParameter(
                self,
                f"{logical_id}ArnParam",
                parameter_name=ssm_param_name,
                string_value=fn.function_arn,
                description=f"Lambda function ARN for {fn.function_name}",
            )
            return param

        def _get_ssm_param_name(function_name: str, base_name: str) -> str:
            """Get SSM parameter name using domain-specific pattern.
            
            Note: We intentionally do NOT use arn_ssm_mappings here because those
            mappings reference specific instance folders (e.g. ocio-aws-test) which
            would cause SSM parameter conflicts when deploying the same lambdas
            across multiple domains (otr, ofos, oft, ocio).
            
            Each domain gets its own SSM parameter path.
            """
            return f"/connect/{project}/{environment_name}/lambda/{base_name}/arn"

        # =====================================================================
        # Discover and deploy lambdas from resources/lambdas
        # =====================================================================
        discovered = discover_lambdas()
        discovered_by_name = {d.name: d for d in discovered}
        print(f"[LambdaStack] Discovered {len(discovered)} lambdas from resources/lambdas")

        created_names: set[str] = set()

        for lambda_def in discovered:
            # Check if this lambda should be deployed
            base_name = self._extract_base_name(lambda_def.name)
            
            # Skip if not in enabled list (unless enabled list is exhaustive)
            if not self._is_lambda_enabled(lambda_def.name, base_name, requested_lambdas):
                continue

            logical_id = self._safe_logical_id(lambda_def.name)
            function_name = self._safe_lambda_name(f"{name_prefix}-{base_name}")
            
            role = _create_base_role(f"{logical_id}Role", lambda_def.vpc_enabled)
            
            # Add specific permissions based on function type
            if "zendesk" in base_name.lower():
                # Zendesk functions don't need additional permissions
                pass
            elif "sms" in base_name.lower() or "phone" in base_name.lower():
                role.add_to_policy(
                    iam.PolicyStatement(actions=["sns:Publish"], resources=["*"])
                )
            
            fn = _create_lambda(
                logical_id=logical_id,
                function_name=function_name,
                entry=lambda_def.source_path,
                role=role,
                handler=lambda_def.handler,
                env=base_env,
                timeout_seconds=lambda_def.timeout,
                memory_size=lambda_def.memory_size,
                needs_vpc=lambda_def.vpc_enabled,
                runtime_str=lambda_def.runtime,
            )
            
            ssm_param_name = _get_ssm_param_name(lambda_def.function_name, base_name)
            param = _finalize_lambda(logical_id, fn, ssm_param_name, base_name)
            # Add both base_name and original folder name for lookup flexibility
            self.lambda_params_by_name[base_name] = param
            self.lambda_arns_by_name[base_name] = fn.function_arn
            # Also store with original folder name
            if lambda_def.name != base_name:
                self.lambda_params_by_name[lambda_def.name] = param
                self.lambda_arns_by_name[lambda_def.name] = fn.function_arn
            # Also store with function_name from JSON for lookup by deployed name
            if lambda_def.function_name and lambda_def.function_name not in self.lambda_arns_by_name:
                self.lambda_arns_by_name[lambda_def.function_name] = fn.function_arn
            created_names.add(base_name)
            created_names.add(lambda_def.name)
            
            print(f"[LambdaStack] Created lambda: {function_name} -> {ssm_param_name}")

        # =====================================================================
        # Create built-in lambdas from lambda/ folder
        # =====================================================================
        lambda_base = os.path.join(os.path.dirname(__file__), "..", "..", "lambda")
        
        # FAQ Content Retrieval (required)
        if "faq-content-retrieval-function" not in created_names:
            faq_entry = os.path.join(lambda_base, "faq_content_retrieval")
            if os.path.isdir(faq_entry):
                role = _create_base_role("FaqLambdaRole", False)
                fn = _create_lambda(
                    logical_id="FaqContentRetrieval",
                    function_name=self._safe_lambda_name(f"{name_prefix}-faq-content-retrieval-function"),
                    entry=faq_entry,
                    role=role,
                    handler="app.lambda_handler",
                    env=base_env,
                )
                param = _finalize_lambda("FaqContentRetrieval", fn, f"/connect/{project}/{environment_name}/lambda/faq-content/arn", "faq-content-retrieval-function")
                self.lambda_params_by_name["faq-content-retrieval-function"] = param
                created_names.add("faq-content-retrieval-function")
                self.lambda_fn = fn
                self.lambda_arn_param = param
        
        # Prompts Lambda (required)
        if "ocfo-prompts-lambda" not in created_names:
            prompts_entry = os.path.join(lambda_base, "ocfo-prompts-lambda")
            if os.path.isdir(prompts_entry):
                role = _create_base_role("PromptsLambdaRole", False)
                fn = _create_lambda(
                    logical_id="PromptsLambda",
                    function_name=self._safe_lambda_name(f"{name_prefix}-ocfo-prompts-lambda"),
                    entry=prompts_entry,
                    role=role,
                    handler="app.lambda_handler",
                )
                param = _finalize_lambda("PromptsLambda", fn, f"/connect/{project}/{environment_name}/lambda/ocfo-prompts/arn", "ocfo-prompts-lambda")
                self.lambda_params_by_name["ocfo-prompts-lambda"] = param
                self.prompts_lambda_param = param
                created_names.add("ocfo-prompts-lambda")

        # VIP Check Lambda
        self.vip_lambda_param = None
        if "vip-check-lambda" in requested_lambdas and "vip-check-lambda" not in created_names:
            vip_entry = os.path.join(lambda_base, "vip-check-lambda")
            if os.path.isdir(vip_entry):
                role = _create_base_role("VipCheckLambdaRole", False)
                fn = _create_lambda(
                    logical_id="VipCheckLambda",
                    function_name=self._safe_lambda_name(f"{name_prefix}-vip-check-lambda"),
                    entry=vip_entry,
                    role=role,
                    env=base_env,
                    handler="app.lambda_handler",
                )
                param = _finalize_lambda("VipCheckLambda", fn, f"/connect/{project}/{environment_name}/lambda/vip-check/arn", "vip-check-lambda")
                self.lambda_params_by_name["vip-check-lambda"] = param
                self.vip_lambda_param = param
                created_names.add("vip-check-lambda")

        # Zendesk Lambda
        self.zendesk_lambda_param = None
        if "zendesk-ticket-status-check-lambda" in requested_lambdas and "zendesk-ticket-status-check-lambda" not in created_names:
            zendesk_entry = os.path.join(lambda_base, "zendesk-ticket-status-check-lambda")
            if os.path.isdir(zendesk_entry):
                role = _create_base_role("ZendeskStatusLambdaRole", False)
                fn = _create_lambda(
                    logical_id="ZendeskStatusLambda",
                    function_name=self._safe_lambda_name(f"{name_prefix}-zendesk-ticket-status-check-lambda"),
                    entry=zendesk_entry,
                    role=role,
                )
                param = _finalize_lambda("ZendeskStatusLambda", fn, f"/connect/{project}/{environment_name}/lambda/zendesk-status/arn", "zendesk-ticket-status-check-lambda")
                self.lambda_params_by_name["zendesk-ticket-status-check-lambda"] = param
                self.zendesk_lambda_param = param
                created_names.add("zendesk-ticket-status-check-lambda")

        # AD Integration Lambda
        self.ad_integration_lambda_param = None
        if "ad-integration-api" in requested_lambdas and "ad-integration-api" not in created_names:
            ad_entry = os.path.join(lambda_base, "ad_integration_api")
            if os.path.isdir(ad_entry):
                role = _create_base_role("AdIntegrationLambdaRole", True)
                role.add_to_policy(iam.PolicyStatement(actions=["sns:Publish"], resources=["*"]))
                fn = _create_lambda(
                    logical_id="AdIntegrationApi",
                    function_name=self._safe_lambda_name(f"{name_prefix}-ad-integration-api"),
                    entry=ad_entry,
                    role=role,
                    env={"HTTP_TIMEOUT_SECONDS": "8", "DEFAULT_COUNTRY_CODE": "+1"},
                    timeout_seconds=30,
                    needs_vpc=True,
                )
                param = _finalize_lambda("AdIntegrationApi", fn, f"/connect/{project}/{environment_name}/lambda/ad-integration/arn", "ad-integration-api")
                self.lambda_params_by_name["ad-integration-api"] = param
                self.ad_integration_lambda_param = param
                created_names.add("ad-integration-api")

        # QIC Dynamic Agent Lambda
        self.qic_lambda_param = None
        if "connect-qic-dynamic-agent" in requested_lambdas and "connect-qic-dynamic-agent" not in created_names:
            qic_entry = os.path.join(lambda_base, "connect-qic-dynamic-agent")
            if os.path.isdir(qic_entry):
                role = _create_base_role("QicDynamicAgentLambdaRole", True)
                fn = _create_lambda(
                    logical_id="QicDynamicAgentLambda",
                    function_name=self._safe_lambda_name(f"{name_prefix}-connect-qic-dynamic-agent"),
                    entry=qic_entry,
                    role=role,
                    handler="app.lambda_handler",
                    needs_vpc=True,
                )
                param = _finalize_lambda("QicDynamicAgentLambda", fn, f"/connect/{project}/{environment_name}/lambda/qic-dynamic-agent/arn", "connect-qic-dynamic-agent")
                self.lambda_params_by_name["connect-qic-dynamic-agent"] = param
                self.qic_lambda_param = param
                created_names.add("connect-qic-dynamic-agent")

        # Ensure we have required lambda references
        if not hasattr(self, "lambda_arn_param"):
            # Create a placeholder if no FAQ lambda was created
            first_param = next(iter(self.lambda_params_by_name.values()), None)
            if first_param:
                self.lambda_arn_param = first_param
                self.lambda_fn = None  # type: ignore

        print(f"[LambdaStack] Created {len(self.lambda_params_by_name)} Lambda functions with SSM params")

    def _extract_base_name(self, name: str) -> str:
        """Extract base name from full lambda name, stripping prefixes."""
        # Common prefixes to strip
        for prefix in ["dc-ocfo-", "ocfo-", "ocio-", "sc-", "oft-", "ofos-"]:
            if name.lower().startswith(prefix):
                name = name[len(prefix):]
                break
        # Also strip UUID suffixes
        name = re.sub(r"-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{6,}$", "", name, flags=re.IGNORECASE)
        return name

    def _is_lambda_enabled(self, full_name: str, base_name: str, enabled_set: set[str]) -> bool:
        """Check if a lambda should be deployed based on enabled list."""
        # Direct match
        if full_name in enabled_set or base_name in enabled_set:
            return True
        # Partial match on base name
        for enabled in enabled_set:
            if enabled.lower() in base_name.lower() or base_name.lower() in enabled.lower():
                return True
        return True  # Deploy all discovered lambdas by default

    def _safe_logical_id(self, name: str) -> str:
        """Create a safe CloudFormation logical ID from a name."""
        # Remove special chars and capitalize
        safe = re.sub(r"[^A-Za-z0-9]", "", name.title())
        return safe or "Lambda"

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
