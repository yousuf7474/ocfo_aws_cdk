import json
import os
from typing import Any, Dict

import aws_cdk as cdk
from aws_cdk import Stage, Environment

from config.project_profiles import ProjectProfile

from .core_stack import CoreStack
from .hours_stack import HoursStack
from .queues_stack import QueuesStack
from .modules_stack import ModulesStack
from .inqueue_flow_stack import InQueueFlowStack
from .contact_flows_stack import ContactFlowsStack
from .dynamodb_stack import DynamoDbStack
from .lambda_stack import LambdaStack
from .external_refs_stack import ExternalRefsStack
try:
    from ..utils.flow_inventory import find_lambda_function_names_in_flows
except ImportError:
    from utils.flow_inventory import find_lambda_function_names_in_flows  # type: ignore

try:
    from ..config.lex_specs import iter_alias_specs
except ImportError:
    try:
        from infra.config.lex_specs import iter_alias_specs  # type: ignore
    except ImportError:
        from config.lex_specs import iter_alias_specs  # type: ignore


class DeployStage(Stage):
    def __init__(
        self,
        scope: cdk.App,
        id: str,
        *,
        project: str,
        environment_name: str,
        project_profile: ProjectProfile,
        stack_name_prefix: str,
        use_kms: bool,
        retain_connect_instance: bool,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        enable_wisdom_data_integration: bool,
        wisdom_data_source_uri: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        stack_prefix = stack_name_prefix

        def load_flow(path: str) -> Dict[str, Any]:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)

        profile = project_profile

        # Core
        core = CoreStack(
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

        # Hours
        hours = HoursStack(
            self,
            f"{stack_prefix}-hours",
            stack_name=f"{stack_prefix}-hours",
            project=project,
            environment_name=environment_name,
            # Use literal SSM parameter path to avoid CFN Parameter Default intrinsics
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            enabled_hours=profile.hours_whitelist,
        )
        hours.add_dependency(core)

        # Queues
        queues = QueuesStack(
            self,
            f"{stack_prefix}-queues",
            stack_name=f"{stack_prefix}-queues",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            hours_arn_lookup=hours.hours_arn_by_key,
            queue_whitelist=profile.queue_whitelist,
        )
        queues.add_dependency(core)
        # Ensure queues are created after hours so the SSM param exists
        queues.add_dependency(hours)

        # Load module templates from repo
        modules_dir = os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows", "modules")
        broadcast_template = load_flow(os.path.join(modules_dir, "BroadcastModule.json"))
        emergency_template = load_flow(os.path.join(modules_dir, "Emergency-Weather Module.json"))

        # Prepare extra modules list (instantiated after lambdas so we can inject lambda params)
        extra_modules: Dict[str, Dict[str, Any]] = {}
        for fname in os.listdir(modules_dir):
            if not fname.lower().endswith(".json"):
                continue
            if fname in ("BroadcastModule.json", "Emergency-Weather Module.json"):
                continue
            path = os.path.join(modules_dir, fname)
            try:
                extra_modules[os.path.splitext(fname)[0]] = load_flow(path)
            except Exception:
                pass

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

        # In-queue
        inqueue = InQueueFlowStack(
            self,
            f"{stack_prefix}-inqueue",
            stack_name=f"{stack_prefix}-inqueue",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
        )
        inqueue.add_dependency(core)

        # External references (existing resources published to SSM)
        # Load Survey flow template (use OCFO-Survey-Flow.json if available, otherwise None)
        survey_template_path = os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows", "OCFO-Survey-Flow.json")
        survey_template = None
        if os.path.exists(survey_template_path):
            try:
                survey_template = load_flow(survey_template_path)
            except Exception:
                # If loading fails, use None - ExternalRefsStack will create a default survey flow
                survey_template = None

        external = ExternalRefsStack(
            self,
            f"{stack_prefix}-external-refs",
            stack_name=f"{stack_prefix}-external-refs",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            connect_instance_id_ssm_param=f"/connect/{project}/{environment_name}/instance/id",
            survey_template=survey_template,
            use_kms=use_kms,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
            enable_wisdom_data_integration=enable_wisdom_data_integration,
            wisdom_data_source_uri=wisdom_data_source_uri,
            lex_alias_whitelist=profile.lex_alias_whitelist,
        )
        external.add_dependency(core)

        # DynamoDB (for Lambda usage)
        ddb = DynamoDbStack(
            self,
            f"{stack_prefix}-ddb",
            stack_name=f"{stack_prefix}-ddb",
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            default_kms_key_arn=default_kms_key_arn,
        )
        ddb.add_dependency(core)

        # Lambda inside VPC (imported), with bundling and env vars
        # Discover any additional lambdas required by flows/modules
        flows_base_dir = os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows")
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
        additional_function_names = sorted([n for n in normalized if n not in known])

        lambda_stack = LambdaStack(
            self,
            f"{stack_prefix}-lambda",
            stack_name=f"{stack_prefix}-lambda",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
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
        lambda_stack.add_dependency(core)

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
        for _bot_spec, alias_spec in iter_alias_specs():
            param_obj = alias_params.get(alias_spec.key)
            if not param_obj:
                continue
            param_name = param_obj.parameter_name
            for legacy in alias_spec.legacy_arns:
                if legacy:
                    lex_arn_params[legacy] = param_name
            for attr in alias_spec.attribute_keys:
                lex_attribute_params[attr] = param_name

        modules = ModulesStack(
            self,
            f"{stack_prefix}-modules",
            stack_name=f"{stack_prefix}-modules",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            broadcast_module_template=broadcast_template,
            emergency_module_template=emergency_template,
            lambda_params_by_name={k: v.parameter_name for k, v in lambda_stack.lambda_params_by_name.items()},
            queue_params=queues.queue_param_names,
            extra_modules=extra_modules,
            lex_attribute_params=lex_attribute_params,
        )
        modules.add_dependency(core)
        modules.add_dependency(lambda_stack)
        modules.add_dependency(queues)

        module_lookup = modules.module_param_paths

        def _require_module(name: str) -> str:
            path = module_lookup.get(name)
            if not path:
                raise ValueError(f"Missing module template '{name}' in modules stack output")
            return path

        # Contact flows
        base_dir = os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows")
        ccu_json = load_flow(os.path.join(base_dir, "OCFO-CCU-MainFlow.json"))
        ccu_cq_json = load_flow(os.path.join(base_dir, "OCFO-CCU-Customer-Queue.json"))
        oft_json = load_flow(os.path.join(base_dir, "OCFO-OFT-Unclaimed-Property-Flow.json"))
        oft_cq_json = load_flow(os.path.join(base_dir, "OCFO-OFT-Unclaimed-Property-Customer-Queue.json"))

        # Build extra contact flows for any remainings in directory
        all_flow_files = [
            f for f in os.listdir(base_dir) if f.lower().endswith(".json")
        ]
        # Exclude ones we explicitly load below
        excluded = {
            "OCFO-CCU-MainFlow.json",
            "OCFO-CCU-Customer-Queue.json",
            "OCFO-OFT-Unclaimed-Property-Flow.json",
            "OCFO-OFT-Unclaimed-Property-Customer-Queue.json",
            "OCFO_OCIO_Service Desk_Flow.json",
            "OCFO_OCIO_SD_SelfService_StatusCheck.json",
            "OCFO-Service Desk-Customer-Queue.json",
        }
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
            if fname in excluded:
                continue
            # Skip sample/legacy flows that reference foreign resources
            lower = fname.lower()
            if lower.startswith("sample") or "userauthentication-flow" in lower or "sd-selfservice-flow" in lower:
                continue
            fpath = os.path.join(base_dir, fname)
            try:
                tmpl = load_flow(fpath)
            except Exception:
                continue
            flow_name = os.path.splitext(fname)[0]
            flow_type = "CUSTOMER_QUEUE" if ("customer-queue" in fname.lower() or "inqueue" in fname.lower()) else "CONTACT_FLOW"
            hours_key = _infer_hours_key(flow_name)
            extra_flows[flow_name] = (tmpl, flow_type, hours_key)

        flows = ContactFlowsStack(
            self,
            f"{stack_prefix}-flows",
            stack_name=f"{stack_prefix}-flows",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            ccu_flow_template=ccu_json,
            ccu_customer_queue_flow_template=ccu_cq_json,
            oft_flow_template=oft_json,
            oft_customer_queue_flow_template=oft_cq_json,
            flow_features=profile.flow_features,
            hours_params=hours_params_for_flows,
            queue_params=queues.queue_param_names,
            module_params={
                "broadcast": _require_module("BroadcastModule"),
                "broadcast_oft": _require_module("BroadcastModule-OFT-Unclaimed-Property"),
                "emergency": _require_module("Emergency-Weather Module"),
                "sms": _require_module("SMS-Module"),
                "reference": _require_module("OFT-CCU-ReferenceNumberModule"),
                "letter": _require_module("OFT-Unclaimed-Property-GetLetterID-Module"),
            },
            inqueue_param=f"/connect/{project}/{environment_name}/flow/inqueue",
            lambda_arn_param=lambda_stack.lambda_arn_param.parameter_name,
            lambda_params_by_name={k: v.parameter_name for k, v in lambda_stack.lambda_params_by_name.items()},
            lex_arn_params=lex_arn_params,
            lex_attribute_params=lex_attribute_params,
            prompt_shortmusic_param=external.prompt_shortmusic_param.parameter_name,
            # Always inject Wisdom assistant param; when USE_KMS=false we create a minimal Assistant without KB.
            wisdom_assistant_param=external.wisdom_assistant_param.parameter_name,
            survey_flow_param=external.survey_flow_param.parameter_name,
            # Service Desk (OCIO) flows and params
            sd_main_flow_template=load_flow(os.path.join(base_dir, "OCFO_OCIO_Service Desk_Flow.json")),
            sd_status_check_flow_template=load_flow(os.path.join(base_dir, "OCFO_OCIO_SD_SelfService_StatusCheck.json")),
            sd_customer_queue_flow_template=load_flow(os.path.join(base_dir, "OCFO-Service Desk-Customer-Queue.json")),
            ocio_hours_id_param=f"/connect/{project}/{environment_name}/hours/ocio/id",
            vip_lambda_param=vip_lambda_param_name,
            zendesk_lambda_param=zendesk_lambda_param_name,
            extra_flows=extra_flows,
        )
        flows.add_dependency(hours)
        flows.add_dependency(queues)
        flows.add_dependency(modules)
        flows.add_dependency(inqueue)
        flows.add_dependency(lambda_stack)
        flows.add_dependency(external)

        # Service Desk flows are now deployed within ContactFlowsStack


