import json
import os
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError
import aws_cdk as cdk
from aws_cdk import Stage, Stack, custom_resources as cr
try:
    from config.project_profiles import ProjectProfile
except ImportError:  # pragma: no cover - fallback when executing as package
    from infra.config.project_profiles import ProjectProfile  # type: ignore
try:
    from config.domain_resources import get_domain_resources
except ImportError:  # pragma: no cover
    from infra.config.domain_resources import get_domain_resources  # type: ignore

from .hours_stack import HoursStack
from .queues_stack import QueuesStack
from .modules_stack import ModulesStack
from .inqueue_flow_stack import InQueueFlowStack
from .contact_flows_stack import ContactFlowsStack
from .dynamodb_stack import DynamoDbStack
from .lambda_stack import LambdaStack
from .external_refs_stack import ExternalRefsStack
# from .bedrock_kb_stack import BedrockKnowledgeBaseStack
try:
    from ..utils.flow_inventory import find_lambda_function_names_in_flows
except ImportError:
    from utils.flow_inventory import find_lambda_function_names_in_flows  # type: ignore

try:
    from ..config.lex_specs import iter_alias_specs, iter_alias_specs_for_domain
except ImportError:
    try:
        from infra.config.lex_specs import iter_alias_specs, iter_alias_specs_for_domain  # type: ignore
    except ImportError:
        from config.lex_specs import iter_alias_specs, iter_alias_specs_for_domain  # type: ignore


# Cache for SSM parameters to avoid repeated API calls during CDK synthesis
_SSM_CACHE: Dict[str, Optional[str]] = {}
_SSM_CLIENT = None


def _get_ssm_client():
    """Get or create a cached SSM client."""
    global _SSM_CLIENT
    if _SSM_CLIENT is None:
        region = os.getenv("AWS_REGION") or os.getenv("CDK_DEFAULT_REGION")
        profile = os.getenv("AWS_PROFILE")
        
        session_kwargs = {}
        if profile:
            session_kwargs["profile_name"] = profile
        if region:
            session_kwargs["region_name"] = region
        
        session = boto3.Session(**session_kwargs)
        _SSM_CLIENT = session.client("ssm")
    return _SSM_CLIENT


def _get_ssm_parameter(param_name: str, region: Optional[str] = None, profile: Optional[str] = None) -> Optional[str]:
    """Fetch a parameter value from SSM Parameter Store (with caching)."""
    # Check cache first
    if param_name in _SSM_CACHE:
        return _SSM_CACHE[param_name]
    
    try:
        ssm = _get_ssm_client()
        response = ssm.get_parameter(Name=param_name, WithDecryption=True)
        value = response["Parameter"]["Value"]
        _SSM_CACHE[param_name] = value
        return value
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterNotFound":
            _SSM_CACHE[param_name] = None
            return None
        raise


def _get_connect_instance_from_ssm(project: str, environment_name: str) -> tuple[Optional[str], Optional[str]]:
    """Fetch Connect instance ID and ARN from SSM parameters, with fallback to env vars and auto-creation."""
    id_param = f"/connect/{project}/{environment_name}/instance/id"
    arn_param = f"/connect/{project}/{environment_name}/instance/arn"
    
    instance_id = _get_ssm_parameter(id_param)
    instance_arn = _get_ssm_parameter(arn_param)
    
    # If SSM parameters don't exist, check environment variables and create SSM parameters
    if not instance_id or not instance_arn:
        instance_identifier = f"{project}-{environment_name}".replace("-", "_").upper()
        env_id = os.getenv(f"{instance_identifier}_CONNECT_INSTANCE_ID")
        env_arn = os.getenv(f"{instance_identifier}_CONNECT_INSTANCE_ARN")
        
        if env_id and env_arn:
            print(f"[DeployStage] SSM parameters not found for {project}/{environment_name}, creating from env vars")
            try:
                ssm_client = _get_ssm_client()
                # Create the parameters synchronously so they exist for CloudFormation
                if not instance_id:
                    ssm_client.put_parameter(
                        Name=id_param,
                        Value=env_id,
                        Type="String",
                        Overwrite=True,
                        Description=f"Connect instance ID for {project}/{environment_name} (created from env var)"
                    )
                    print(f"[DeployStage] Created SSM parameter: {id_param}")
                if not instance_arn:
                    ssm_client.put_parameter(
                        Name=arn_param,
                        Value=env_arn,
                        Type="String",
                        Overwrite=True,
                        Description=f"Connect instance ARN for {project}/{environment_name} (created from env var)"
                    )
                    print(f"[DeployStage] Created SSM parameter: {arn_param}")
                # Update cache
                _SSM_CACHE[id_param] = env_id
                _SSM_CACHE[arn_param] = env_arn
                return env_id, env_arn
            except Exception as e:
                print(f"[DeployStage] Warning: Could not create SSM parameters from env vars: {e}")
                # Return env vars anyway - InstanceParamsStack will create them during deployment
                return env_id, env_arn
    
    return instance_id, instance_arn


def _get_basic_queue_arn_from_ssm(project: str, environment_name: str) -> Optional[str]:
    """Fetch BasicQueue ARN from SSM parameter, with fallback to env vars and auto-creation."""
    param_name = f"/connect/{project}/{environment_name}/queue/BasicQueue/arn"
    queue_arn = _get_ssm_parameter(param_name)
    
    # If SSM parameter doesn't exist, check environment variable and create SSM parameter
    if not queue_arn:
        instance_identifier = f"{project}-{environment_name}".replace("-", "_").upper()
        env_queue_arn = os.getenv(f"{instance_identifier}_BASIC_QUEUE_ARN")
        
        if env_queue_arn:
            print(f"[DeployStage] BasicQueue SSM parameter not found for {project}/{environment_name}, creating from env var")
            try:
                ssm_client = _get_ssm_client()
                ssm_client.put_parameter(
                    Name=param_name,
                    Value=env_queue_arn,
                    Type="String",
                    Overwrite=True,
                    Description=f"BasicQueue ARN for {project}/{environment_name} (created from env var)"
                )
                print(f"[DeployStage] Created SSM parameter: {param_name}")
                # Update cache
                _SSM_CACHE[param_name] = env_queue_arn
                return env_queue_arn
            except Exception as e:
                print(f"[DeployStage] Warning: Could not create BasicQueue SSM parameter from env var: {e}")
                # Return env var anyway
                return env_queue_arn
    
    return queue_arn


class InstanceParamsStack(Stack):
    """Ensures Connect instance ID/ARN parameters are present/updated in SSM."""

    def __init__(
        self,
        scope: cdk.App | Stage,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_id: str,
        connect_instance_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        id_param = f"/connect/{project}/{environment_name}/instance/id"
        arn_param = f"/connect/{project}/{environment_name}/instance/arn"

        def _upsert_param(logical_id: str, name: str, value: str) -> None:
            cr.AwsCustomResource(
                self,
                logical_id,
                on_create=cr.AwsSdkCall(
                    service="SSM",
                    action="putParameter",
                    parameters={"Name": name, "Value": value, "Type": "String", "Overwrite": True},
                    physical_resource_id=cr.PhysicalResourceId.of(f"{name}-param"),
                ),
                on_update=cr.AwsSdkCall(
                    service="SSM",
                    action="putParameter",
                    parameters={"Name": name, "Value": value, "Type": "String", "Overwrite": True},
                    physical_resource_id=cr.PhysicalResourceId.of(f"{name}-param"),
                ),
                policy=cr.AwsCustomResourcePolicy.from_sdk_calls(
                    resources=cr.AwsCustomResourcePolicy.ANY_RESOURCE
                ),
            )

        _upsert_param("ConnectInstanceIdParamWriter", id_param, connect_instance_id)
        _upsert_param("ConnectInstanceArnParamWriter", arn_param, connect_instance_arn)

        self.connect_instance_id_param = id_param
        self.connect_instance_arn_param = arn_param


class DeployStage(Stage):
    def __init__(
        self,
        scope: cdk.App,
        id: str,
        *,
        project: str,
        environment_name: str,
        project_profile: ProjectProfile,
        stack_prefix: str,
        domain: str,
        use_kms: bool,
        retain_connect_instance: bool,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)
        # Kept for API compatibility; Connect instance is managed externally
        self._retain_connect_instance = retain_connect_instance

        def load_flow(path: str) -> Dict[str, Any]:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)

        profile = project_profile
        domain_resources = get_domain_resources(domain)
        if domain_resources.slug != domain:
            raise ValueError(
                f"Domain resources slug '{domain_resources.slug}' does not match requested domain '{domain}'."
            )
        expected_flow_root = f"connect_flows/{domain_resources.slug}"
        if domain_resources.flow_root.replace("\\", "/") != expected_flow_root:
            raise ValueError(
                f"Domain '{domain_resources.slug}' must use flow root '{expected_flow_root}'."
            )
        if not project.startswith(domain_resources.slug):
            raise ValueError(
                f"Project '{project}' does not appear to belong to domain '{domain_resources.slug}'. "
                "Ensure each stack only targets its matching Connect instance."
            )

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        flows_base_dir = os.path.join(repo_root, domain_resources.flow_root)
        if not os.path.isdir(flows_base_dir):
            raise ValueError(
                f"Flow root '{domain_resources.flow_root}' for domain '{domain_resources.slug}' "
                f"was not found under repository root '{repo_root}'."
            )
        normalized_flow_root = os.path.normpath(flows_base_dir)
        flow_root_prefix = normalized_flow_root + os.sep

        def _resolve_repo_path(relative_path: str, *, kind: str) -> str:
            abs_path = os.path.normpath(os.path.join(repo_root, relative_path))
            if not abs_path.startswith(flow_root_prefix):
                raise ValueError(
                    f"{kind} '{relative_path}' is outside the '{domain_resources.slug}' domain folder "
                    f"('{domain_resources.flow_root}')."
                )
            if not os.path.exists(abs_path):
                raise ValueError(
                    f"{kind} '{relative_path}' for domain '{domain_resources.slug}' does not exist."
                )
            return abs_path

        flow_origin_paths: Dict[str, str] = {}

        def _register_flow_origin(name: str, relative_path: str) -> None:
            flow_origin_paths[name] = relative_path.replace("\\", "/")

        def _load_optional_flow(logical_name: str) -> Dict[str, Any] | None:
            relative_path = domain_resources.flow_files.get(logical_name)
            if not relative_path:
                return None
            abs_path = _resolve_repo_path(relative_path, kind=f"Flow '{logical_name}'")
            _register_flow_origin(logical_name, relative_path)
            return load_flow(abs_path)

        # Connect instance references - fetch from SSM (primary) or fall back to env vars
        instance_identifier = f"{project}-{environment_name}".replace("-", "_").upper()
        
        # Try SSM first for Connect instance ID and ARN
        connect_instance_id, connect_instance_arn = _get_connect_instance_from_ssm(project, environment_name)
        
        if not connect_instance_id or not connect_instance_arn:
            # Fall back to environment variables if SSM params don't exist
            env_id = os.getenv(f"{instance_identifier}_CONNECT_INSTANCE_ID")
            env_arn = os.getenv(f"{instance_identifier}_CONNECT_INSTANCE_ARN")
            if env_id and env_arn:
                print(f"[DeployStage] Connect instance for {project}/{environment_name} not found in SSM, using env vars")
                connect_instance_id = env_id
                connect_instance_arn = env_arn
            else:
                raise ValueError(
                    f"Connect instance ID/ARN for '{project}/{environment_name}' not found in SSM "
                    f"(checked /connect/{project}/{environment_name}/instance/id and /connect/{project}/{environment_name}/instance/arn). "
                    f"Please ensure the SSM parameters exist or set environment variables "
                    f"{instance_identifier}_CONNECT_INSTANCE_ID and {instance_identifier}_CONNECT_INSTANCE_ARN."
                )
        else:
            print(f"[DeployStage] Using Connect instance from SSM for {project}/{environment_name}: {connect_instance_id}")
        
        # Try SSM first for BasicQueue ARN
        precreated_basic_queue_arn = _get_basic_queue_arn_from_ssm(project, environment_name)
        if not precreated_basic_queue_arn:
            # Fall back to environment variable
            basic_queue_env_var = f"{instance_identifier}_BASIC_QUEUE_ARN"
            precreated_basic_queue_arn = os.getenv(basic_queue_env_var)
            if precreated_basic_queue_arn:
                print(f"[DeployStage] BasicQueue ARN for {project}/{environment_name} not found in SSM, using env var")
        else:
            print(f"[DeployStage] Using BasicQueue ARN from SSM for {project}/{environment_name}")

        # SSM parameter paths for Connect instance
        connect_instance_id_param = f"/connect/{project}/{environment_name}/instance/id"
        connect_instance_arn_param = f"/connect/{project}/{environment_name}/instance/arn"
        
        # Create/update SSM params only if values were provided (ensures they exist for other stacks)
        instance_params = InstanceParamsStack(
            self,
            f"{stack_prefix}-instance-params",
            project=project,
            environment_name=environment_name,
            connect_instance_id=connect_instance_id,
            connect_instance_arn=connect_instance_arn,
        )

        # Hours
        hours = HoursStack(
            self,
            f"{stack_prefix}-hours",
            stack_name=f"{stack_prefix}-connect-resources-hours",
            project=project,
            environment_name=environment_name,
            # Use literal SSM parameter path to avoid CFN Parameter Default intrinsics
            connect_instance_arn_ssm_param=connect_instance_arn_param,
            enabled_hours=profile.hours_whitelist,
        )

        # Queues
        queues = QueuesStack(
            self,
            f"{stack_prefix}-queues",
            stack_name=f"{stack_prefix}-connect-resources-queues",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=connect_instance_arn_param,
            hours_arn_lookup=hours.hours_arn_by_key,
            queue_whitelist=profile.queue_whitelist,
            precreated_queue_arns={"BasicQueue": precreated_basic_queue_arn} if precreated_basic_queue_arn else None,
        )
        # Ensure queues are created after hours so the SSM param exists
        queues.add_dependency(hours)
        queues.add_dependency(instance_params)

        module_templates: Dict[str, Dict[str, Any]] = {}
        for logical_name, relative_path in domain_resources.module_files.items():
            module_templates[logical_name] = load_flow(
                _resolve_repo_path(relative_path, kind=f"Module '{logical_name}'")
            )

        def _require_module_template(name: str) -> Dict[str, Any]:
            template = module_templates.get(name)
            if template is None:
                raise ValueError(
                    f"Module template '{name}' is not defined for domain '{domain_resources.slug}'."
                )
            return template

        broadcast_template = None
        emergency_template = None
        extra_modules: Dict[str, Dict[str, Any]] = {}
        modules_enabled = len(module_templates) > 0
        if modules_enabled:
            broadcast_template = _require_module_template("BroadcastModule")
            emergency_template = _require_module_template("Emergency-Weather Module")
            extra_modules = {
                name: template
                for name, template in module_templates.items()
                if name not in ("BroadcastModule", "Emergency-Weather Module")
            }

        # Build lookup of hours ID parameters for contact flows
        hours_param_lookup = dict(hours.hours_id_param_names)
        hours_params_for_flows: Dict[str, str] = {}

        def _maybe_map(src_key: str, dest_key: str | None = None) -> None:
            value = hours_param_lookup.get(src_key)
            if value:
                hours_params_for_flows[dest_key or src_key] = value

        _maybe_map("ccu")
        _maybe_map("oft")
        _maybe_map("oft_callback")
        _maybe_map("ccu_callback")
        _maybe_map("ocio_callback", "sd_callback")
        _maybe_map("difs")
        _maybe_map("difs_callback")
        _maybe_map("ocio")

        # In-queue
        inqueue = InQueueFlowStack(
            self,
            f"{stack_prefix}-inqueue",
            stack_name=f"{stack_prefix}-connect-resources-inqueue",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=connect_instance_arn_param,
        )

        # External references (existing resources published to SSM)
        survey_template = None
        if domain_resources.survey_template:
            survey_template = load_flow(
                _resolve_repo_path(
                    domain_resources.survey_template,
                    kind="Survey template",
                )
            )

        external = ExternalRefsStack(
            self,
            f"{stack_prefix}-external-refs",
            stack_name=f"{stack_prefix}-connect-resources-external-refs",
            project=project,
            environment_name=environment_name,
            domain=domain,
            connect_instance_arn_ssm_param=connect_instance_arn_param,
            connect_instance_id_ssm_param=connect_instance_id_param,
            survey_template=survey_template,
            use_kms=use_kms,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
            lex_alias_whitelist=profile.lex_alias_whitelist,
        )

        # DynamoDB (for Lambda usage)
        ddb = DynamoDbStack(
            self,
            f"{stack_prefix}-ddb",
            stack_name=f"{stack_prefix}-connect-resources-ddb",
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            default_kms_key_arn=default_kms_key_arn,
        )

        # Lambda inside VPC (imported), with bundling and env vars
        # Discover any additional lambdas required by flows/modules
        discovered_names, _name_map = find_lambda_function_names_in_flows(flows_base_dir, project=project, environment=environment_name)
        # Known functions already provisioned by this stack:
        known = {
            "faq-content-retrieval-function",
            "ad-integration-api",
            "vip-check-lambda",
            "zendesk-ticket-status-check-lambda",
            "ocfo-prompts-lambda",
            "connect-qic-dynamic-agent",
        }
        # Normalize discovered names by stripping project-environment prefix, then filter against known
        normalized: set[str] = set()
        pe_prefix = f"{project}-{environment_name}-"
        for name in discovered_names:
            base = name[len(pe_prefix) :] if name.startswith(pe_prefix) else name
            normalized.add(base)
        allowed_lambda_names = set(profile.lambda_whitelist)
        missing_lambda_names = sorted(name for name in normalized if name not in allowed_lambda_names)
        if missing_lambda_names:
            raise ValueError(
                f"Domain '{domain_resources.slug}' flows reference Lambda functions "
                f"({', '.join(missing_lambda_names)}) that are not enabled in the '{profile.project_name}'"
                " project profile. Update the profile or flows so that each domain only uses its own Lambdas."
            )
        additional_function_names = sorted(
            [n for n in normalized if n not in known and n in allowed_lambda_names]
        )

        lambda_stack = LambdaStack(
            self,
            f"{stack_prefix}-lambda",
            stack_name=f"{stack_prefix}-connect-resources-lambda",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=connect_instance_arn_param,
            dynamodb_table_name_param=ddb.table_name_param.parameter_name,
            dynamodb_table_arn=ddb.table.table_arn,
            vpc_id=os.getenv("VPC_ID", ""),
            ddb_endpoint=os.getenv("DDB_ENDPOINT", ""),
            s3_endpoint=os.getenv("S3_ENDPOINT", ""),
            use_kms=use_kms,
            default_kms_key_arn=default_kms_key_arn,
            additional_function_names=additional_function_names,
            enabled_lambda_names=profile.lambda_whitelist,
        )
        lambda_stack.add_dependency(ddb)

        vip_lambda_param_name = (
            lambda_stack.vip_lambda_param.parameter_name if lambda_stack.vip_lambda_param else None
        )
        zendesk_lambda_param_name = (
            lambda_stack.zendesk_lambda_param.parameter_name if lambda_stack.zendesk_lambda_param else None
        )

        # Modules (now that lambda params are known)
        alias_params = external.lex_alias_params
        lex_arn_params: Dict[str, str] = {}
        lex_attribute_params: Dict[str, str] = {}
        # Use domain-specific alias specs to avoid cross-domain key mismatches
        for _bot_spec, alias_spec in iter_alias_specs_for_domain(domain_resources.slug):
            param_obj = alias_params.get(alias_spec.key)
            if not param_obj:
                continue
            param_name = param_obj.parameter_name
            for legacy in alias_spec.legacy_arns:
                if legacy:
                    lex_arn_params[legacy] = param_name
            for attr in alias_spec.attribute_keys:
                lex_attribute_params[attr] = param_name

        # Note: Lex aliases are deployed externally via deploy-lex-bots.ps1 script
        # The SSM parameters are looked up by ExternalRefsStack from existing values
        # If an alias is missing, deployment will fail when the SSM lookup fails

        modules = None
        module_lookup: Dict[str, str] = {}
        module_params: Dict[str, str] = {}

        if modules_enabled:
            modules = ModulesStack(
                self,
                f"{stack_prefix}-modules",
                stack_name=f"{stack_prefix}-connect-resources-modules",
                project=project,
                environment_name=environment_name,
                connect_instance_arn_ssm_param=connect_instance_arn_param,
                broadcast_module_template=broadcast_template,  # type: ignore[arg-type]
                emergency_module_template=emergency_template,  # type: ignore[arg-type]
                lambda_params_by_name={k: v.parameter_name for k, v in lambda_stack.lambda_params_by_name.items()},
                queue_params=queues.queue_param_names,
                extra_modules=extra_modules,
                lex_attribute_params=lex_attribute_params,
            )
            modules.add_dependency(external)
            modules.add_dependency(lambda_stack)
            modules.add_dependency(queues)

            module_lookup = modules.module_param_paths

            def _register_module_alias(template_name: str, alias_key: str) -> None:
                path = module_lookup.get(template_name)
                if path:
                    module_params[alias_key] = path
                    return
                if template_name in domain_resources.module_files:
                    raise ValueError(
                        f"Module template '{template_name}' is defined for domain '{domain_resources.slug}' "
                        "but was not rendered by the Modules stack."
                    )

            for template_name, alias_key in (
                ("BroadcastModule", "broadcast"),
                ("BroadcastModule-OFT-Unclaimed-Property", "broadcast_oft"),
                ("Emergency-Weather Module", "emergency"),
                ("SMS-Module", "sms"),
                ("OFT-CCU-ReferenceNumberModule", "reference"),
                ("OFT-Unclaimed-Property-GetLetterID-Module", "letter"),
            ):
                _register_module_alias(template_name, alias_key)

        # Contact flows
        ccu_json = _load_optional_flow("OCFO-CCU-MainFlow")
        ccu_cq_json = _load_optional_flow("OCFO-CCU-Customer-Queue")
        oft_json = _load_optional_flow("OCFO-OFT-Unclaimed-Property-Flow")
        oft_cq_json = _load_optional_flow("OCFO-OFT-Unclaimed-Property-Customer-Queue")

        # Build extra contact flows for any remainings in directory
        core_flow_names = {
            "OCFO-CCU-MainFlow",
            "OCFO-CCU-Customer-Queue",
            "OCFO-OFT-Unclaimed-Property-Flow",
            "OCFO-OFT-Unclaimed-Property-Customer-Queue",
            "OCFO-OCIO-Service-Desk-Flow",
            "OCFO-OCIO-SD-SelfService-StatusCheck",
            "OCFO-Service-Desk-Customer-Queue",
        }
        known_flow_relpaths = {
            domain_resources.flow_files[name].replace("\\", "/")
            for name in core_flow_names
            if name in domain_resources.flow_files
        }
        known_module_relpaths = {p.replace("\\", "/") for p in domain_resources.module_files.values()}
        survey_relpath = (
            domain_resources.survey_template.replace("\\", "/") if domain_resources.survey_template else None
        )

        def _flow_rel_path(filename: str) -> str:
            return f"{domain_resources.flow_root}/{filename}".replace("\\", "/")

        all_flow_files = sorted(
            f for f in os.listdir(flows_base_dir) if f.lower().endswith(".json")
        )

        def _should_ignore_flow_file(name: str) -> bool:
            lower = name.lower()
            return lower.startswith("sample") or "userauthentication-flow" in lower or "sd-selfservice-flow" in lower

        ignored_flow_files: List[str] = []
        def _infer_hours_key(flow_name: str) -> str | None:
            upper = flow_name.upper()
            if "OFT" in upper:
                return "oft"
            if "SD" in upper or "SERVICE" in upper:
                return "sd_callback"
            if "DIFS" in upper or "CCU" in upper:
                return "ccu"
            return None

        extra_flows: Dict[str, tuple[Dict[str, Any], str, str | None]] = {}
        for fname in all_flow_files:
            rel_path = _flow_rel_path(fname)
            if rel_path in known_flow_relpaths or rel_path in known_module_relpaths:
                continue
            if survey_relpath and rel_path == survey_relpath:
                continue
            lower = fname.lower()
            if _should_ignore_flow_file(fname):
                ignored_flow_files.append(rel_path)
                continue
            if "module" in lower:
                ignored_flow_files.append(rel_path)
                continue
            fpath = os.path.join(flows_base_dir, fname)
            try:
                tmpl = load_flow(fpath)
            except Exception:
                continue
            flow_name = os.path.splitext(fname)[0]
            flow_type = "CUSTOMER_QUEUE" if ("customer-queue" in lower or "inqueue" in lower) else "CONTACT_FLOW"
            hours_key = _infer_hours_key(flow_name)
            extra_flows[flow_name] = (tmpl, flow_type, hours_key)
            _register_flow_origin(flow_name, rel_path)

        for flow_name, relative_path in domain_resources.flow_files.items():
            if flow_name in core_flow_names or flow_name in extra_flows:
                continue
            abs_path = _resolve_repo_path(relative_path, kind=f"Flow '{flow_name}'")
            tmpl = load_flow(abs_path)
            lower = flow_name.lower()
            flow_type = "CUSTOMER_QUEUE" if ("customer-queue" in lower or "inqueue" in lower) else "CONTACT_FLOW"
            hours_key = _infer_hours_key(flow_name)
            extra_flows[flow_name] = (tmpl, flow_type, hours_key)
            _register_flow_origin(flow_name, relative_path)

        recognized_relpaths = set(flow_origin_paths.values())
        # Treat declared flows as recognized even if their templates are loaded later
        recognized_relpaths.update(known_flow_relpaths)
        if survey_relpath:
            recognized_relpaths.add(survey_relpath)
        for rel_path in known_module_relpaths:
            recognized_relpaths.add(rel_path)
        for fname in all_flow_files:
            rel_path = _flow_rel_path(fname)
            if rel_path in known_module_relpaths:
                continue
            if survey_relpath and rel_path == survey_relpath:
                continue
            if rel_path in recognized_relpaths:
                continue
            if _should_ignore_flow_file(fname) or "module" in fname.lower():
                continue
            raise ValueError(
                f"Flow file '{rel_path}' under domain '{domain_resources.slug}' is not registered for deployment. "
                "Add it to domain_resources or remove the file."
            )

        print(
            f"[DeployStage:{domain_resources.slug}] flows scheduled: {sorted(flow_origin_paths.items())}; "
            f"ignored candidates: {sorted(ignored_flow_files)}"
        )

        if profile.flow_features.include_ccu and ccu_json is None:
            raise ValueError(
                f"Flow template 'OCFO-CCU-MainFlow' is not available for domain '{domain_resources.slug}'."
            )
        if profile.flow_features.include_ccu_customer_queue and ccu_cq_json is None:
            raise ValueError(
                f"Flow template 'OCFO-CCU-Customer-Queue' is not available for domain '{domain_resources.slug}'."
            )
        if profile.flow_features.include_oft and oft_json is None:
            raise ValueError(
                f"Flow template 'OCFO-OFT-Unclaimed-Property-Flow' is not available for domain '{domain_resources.slug}'."
            )
        if profile.flow_features.include_oft_customer_queue and oft_cq_json is None:
            raise ValueError(
                f"Flow template 'OCFO-OFT-Unclaimed-Property-Customer-Queue' is not available for domain '{domain_resources.slug}'."
            )
        sd_main_flow_template = _load_optional_flow("OCFO-OCIO-Service-Desk-Flow")
        sd_status_check_flow_template = _load_optional_flow("OCFO-OCIO-SD-SelfService-StatusCheck")
        sd_customer_queue_flow_template = _load_optional_flow("OCFO-Service-Desk-Customer-Queue")

        if profile.flow_features.include_service_desk:
            missing_sd = [
                name
                for name, template in (
                    ("OCFO-OCIO-Service-Desk-Flow", sd_main_flow_template),
                    ("OCFO-OCIO-SD-SelfService-StatusCheck", sd_status_check_flow_template),
                    ("OCFO-Service-Desk-Customer-Queue", sd_customer_queue_flow_template),
                )
                if template is None
            ]
            if missing_sd:
                raise ValueError(
                    f"Domain '{domain_resources.slug}' is missing Service Desk flows: {', '.join(missing_sd)}"
                )

        flows = ContactFlowsStack(
            self,
            f"{stack_prefix}-flows",
            stack_name=f"{stack_prefix}-connect-resources-flows",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=connect_instance_arn_param,
            domain=domain_resources.slug,
            flow_origin_paths=flow_origin_paths,
            ccu_flow_template=ccu_json,
            ccu_customer_queue_flow_template=ccu_cq_json,
            oft_flow_template=oft_json,
            oft_customer_queue_flow_template=oft_cq_json,
            flow_features=profile.flow_features,
            hours_params=hours_params_for_flows,
            queue_params=queues.queue_param_names,
            module_params=module_params,
            inqueue_param=f"/connect/{project}/{environment_name}/flow/inqueue",
            lambda_arn_param=lambda_stack.lambda_arn_param.parameter_name,
            lambda_params_by_name={k: v.parameter_name for k, v in lambda_stack.lambda_params_by_name.items()},
            lex_arn_params=lex_arn_params,
            lex_attribute_params=lex_attribute_params,
            prompt_shortmusic_param=external.prompt_shortmusic_param.parameter_name,
            survey_flow_param=external.survey_flow_param.parameter_name,
            # Service Desk (OCIO) flows and params
            sd_main_flow_template=sd_main_flow_template,
            sd_status_check_flow_template=sd_status_check_flow_template,
            sd_customer_queue_flow_template=sd_customer_queue_flow_template,
            ocio_hours_id_param=f"/connect/{project}/{environment_name}/hours/ocio/id",
            vip_lambda_param=vip_lambda_param_name,
            zendesk_lambda_param=zendesk_lambda_param_name,
            extra_flows=extra_flows,
        )
        flows.add_dependency(hours)
        flows.add_dependency(queues)
        if modules:
            flows.add_dependency(modules)
        flows.add_dependency(inqueue)
        flows.add_dependency(lambda_stack)
        flows.add_dependency(external)

        # Service Desk flows are now deployed within ContactFlowsStack


