"""
Deploy stage that orchestrates all stacks with proper dependency order.

Dependency Order:
0. Connect Instance Parameters (instance ID/ARN)
1. DynamoDB (table for Lambda usage)
2. Lambda (requires DynamoDB) - exports function ARNs
3. Hours Stack - exports hours ARNs
4. Lex Bots Stack (deploys Lex V2 bots via CDK) - exports bot ARNs
5. External Refs Stack (prompts, survey flow, Lex references)
6. Queues Stack - exports queue ARNs
7. InQueue Flow Stack
8. Modules Stack - exports module ARNs
9. Contact Flows Stack (requires all above) - uses ARN tokens directly

No SSM placeholder approach - ARNs are passed directly via CDK tokens and 
CloudFormation cross-stack references for proper dependency ordering.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import aws_cdk as cdk
from aws_cdk import Stage, Stack, custom_resources as cr

try:
    from config.project_profiles import ProjectProfile
except ImportError:  # pragma: no cover
    from infra.config.project_profiles import ProjectProfile  # type: ignore

try:
    from config.domain_resources import get_domain_resources
except ImportError:  # pragma: no cover
    from infra.config.domain_resources import get_domain_resources  # type: ignore

try:
    from ..utils.ssm_helpers import (
        get_connect_instance_params,
        get_basic_queue_arn,
    )
    from ..utils.resource_discovery import (
        discover_lambdas,
        discover_lexbots,
        get_instance_folder_for_environment,
    )
except ImportError:  # pragma: no cover
    from utils.ssm_helpers import (  # type: ignore
        get_connect_instance_params,
        get_basic_queue_arn,
    )
    from utils.resource_discovery import (  # type: ignore
        discover_lambdas,
        discover_lexbots,
        get_instance_folder_for_environment,
    )

from .hours_stack import HoursStack
from .queues_stack import QueuesStack
from .routing_profiles_stack import RoutingProfilesStack
from .modules_stack import ModulesStack
from .inqueue_flow_stack import InQueueFlowStack
from .contact_flows_stack import ContactFlowsStack
from .dynamodb_stack import DynamoDbStack
from .lambda_stack import LambdaStack
from .lex_stack import LexBotsStack
from .external_refs_stack import ExternalRefsStack

try:
    from ..utils.flow_inventory import find_lambda_function_names_in_flows
except ImportError:
    from utils.flow_inventory import find_lambda_function_names_in_flows  # type: ignore

try:
    from ..config.lex_specs import iter_alias_specs_for_domain
except ImportError:
    try:
        from infra.config.lex_specs import iter_alias_specs_for_domain  # type: ignore
    except ImportError:
        from config.lex_specs import iter_alias_specs_for_domain  # type: ignore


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

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        
        # Determine the Connect instance folder for this environment
        instance_folder = get_instance_folder_for_environment(domain, environment_name)
        print(f"[DeployStage] Using instance folder: {instance_folder} for domain={domain}, env={environment_name}")

        # =================================================================
        # Ensure Connect Instance Parameters Exist
        # =================================================================
        connect_instance_id, connect_instance_arn = get_connect_instance_params(project, environment_name)
        
        if not connect_instance_id or not connect_instance_arn:
            raise ValueError(
                f"Connect instance ID/ARN for '{project}/{environment_name}' not found. "
                f"Set environment variables or create SSM parameters: "
                f"/connect/{project}/{environment_name}/instance/id and "
                f"/connect/{project}/{environment_name}/instance/arn"
            )
        
        print(f"[DeployStage] Using Connect instance: {connect_instance_id}")

        connect_instance_id_param = f"/connect/{project}/{environment_name}/instance/id"
        connect_instance_arn_param = f"/connect/{project}/{environment_name}/instance/arn"

        # Create/update SSM params for instance
        instance_params = InstanceParamsStack(
            self,
            f"{stack_prefix}-instance-params",
            project=project,
            environment_name=environment_name,
            connect_instance_id=connect_instance_id,
            connect_instance_arn=connect_instance_arn,
        )

        # =================================================================
        # Step 1: DynamoDB (no dependencies)
        # =================================================================
        ddb = DynamoDbStack(
            self,
            f"{stack_prefix}-ddb",
            stack_name=f"{stack_prefix}-connect-resources-ddb",
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            default_kms_key_arn=default_kms_key_arn,
        )

        # =================================================================
        # Step 2: Lambda (depends on DynamoDB)
        # =================================================================
        # Discover lambdas from resources/lambdas
        discovered_lambdas = discover_lambdas()
        discovered_lambda_names = [l.name for l in discovered_lambdas]
        print(f"[DeployStage] Discovered {len(discovered_lambdas)} lambdas from resources/lambdas: {discovered_lambda_names}")

        # Also discover lambdas referenced in flows
        flows_base_dir = os.path.join(repo_root, "resources", "connect", "instances", instance_folder, "flows")
        if os.path.isdir(flows_base_dir):
            flow_lambda_names, _ = find_lambda_function_names_in_flows(flows_base_dir, project=project, environment=environment_name)
        else:
            flow_lambda_names = set()
        
        # Combine discovered and flow-referenced lambdas
        all_lambda_names = set(discovered_lambda_names) | set(flow_lambda_names)
        
        # Get BasicQueue ARN
        precreated_basic_queue_arn = get_basic_queue_arn(project, environment_name)
        if precreated_basic_queue_arn:
            print(f"[DeployStage] Using BasicQueue ARN from SSM/env")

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
            additional_function_names=list(all_lambda_names),
            enabled_lambda_names=profile.lambda_whitelist,
        )
        lambda_stack.add_dependency(ddb)
        lambda_stack.add_dependency(instance_params)

        # =================================================================
        # Step 3: Hours Stack
        # =================================================================
        hours = HoursStack(
            self,
            f"{stack_prefix}-hours",
            stack_name=f"{stack_prefix}-connect-resources-hours",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=connect_instance_arn_param,
            enabled_hours=profile.hours_whitelist,
        )
        hours.add_dependency(instance_params)

        # External refs (prompts, survey flow, lex alias lookups)
        survey_template = None
        if domain_resources.survey_template:
            survey_path = os.path.join(repo_root, domain_resources.survey_template)
            if os.path.isfile(survey_path):
                survey_template = load_flow(survey_path)

        # =================================================================
        # Step 5: Lex Bots Stack (deploys Lex V2 bots via CDK)
        # =================================================================
        lex_bots = LexBotsStack(
            self,
            f"{stack_prefix}-lex-bots",
            stack_name=f"{stack_prefix}-connect-resources-lex-bots",
            project=project,
            environment_name=environment_name,
            domain=domain,
            connect_instance_arn=connect_instance_arn,  # For CfnIntegrationAssociation
            lambda_params_by_name={k: v.parameter_name for k, v in lambda_stack.lambda_params_by_name.items()},
        )
        lex_bots.add_dependency(lambda_stack)
        lex_bots.add_dependency(instance_params)  # Ensure Connect instance is ready

        # =================================================================
        # Step 6: External Refs Stack (references Lex bots, creates prompts/survey)
        # =================================================================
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
            lex_bot_params=lex_bots.bot_alias_params,
            lex_ssm_by_bot=lex_bots.lex_ssm_by_bot,
        )
        external.add_dependency(lambda_stack)
        external.add_dependency(hours)
        external.add_dependency(lex_bots)  # ExternalRefsStack uses Lex bot SSM params

        # =================================================================
        # Step 7: Queues Stack
        # =================================================================
        queues = QueuesStack(
            self,
            f"{stack_prefix}-queues",
            stack_name=f"{stack_prefix}-connect-resources-queues",
            project=project,
            environment_name=environment_name,
            connect_instance_arn=connect_instance_arn,
            hours_arn_lookup=hours.hours_arn_by_key,
            queue_whitelist=profile.queue_whitelist,
            precreated_queue_arns={"BasicQueue": precreated_basic_queue_arn} if precreated_basic_queue_arn else None,
            instance_folder=instance_folder,
        )
        queues.add_dependency(hours)
        queues.add_dependency(instance_params)

        # =================================================================
        # Step 7b: Routing Profiles Stack
        # =================================================================
        routing_profiles = RoutingProfilesStack(
            self,
            f"{stack_prefix}-routing-profiles",
            stack_name=f"{stack_prefix}-connect-resources-routing-profiles",
            project=project,
            environment_name=environment_name,
            connect_instance_arn=connect_instance_arn,
            queue_arns=queues.queue_arns,
            instance_folder=instance_folder,
        )
        routing_profiles.add_dependency(queues)
        routing_profiles.add_dependency(instance_params)

        # =================================================================
        # Step 8: InQueue Flow Stack
        # =================================================================
        inqueue = InQueueFlowStack(
            self,
            f"{stack_prefix}-inqueue",
            stack_name=f"{stack_prefix}-connect-resources-inqueue",
            project=project,
            environment_name=environment_name,
            connect_instance_arn=connect_instance_arn,
        )
        inqueue.add_dependency(instance_params)

        # =================================================================
        # Step 9: Modules Stack
        # =================================================================
        module_templates: Dict[str, Dict[str, Any]] = {}
        
        # First try loading from domain_resources.module_files (legacy connect_flows paths)
        for logical_name, relative_path in domain_resources.module_files.items():
            module_path = os.path.join(repo_root, relative_path)
            if os.path.isfile(module_path):
                module_templates[logical_name] = load_flow(module_path)
        
        # Also load modules from resources/connect/instances/{instance_folder}/modules/
        instance_modules_path = os.path.join(repo_root, "resources", "connect", "instances", instance_folder, "modules")
        if os.path.isdir(instance_modules_path):
            for fname in os.listdir(instance_modules_path):
                if not fname.endswith(".json"):
                    continue
                module_name = fname.replace(".json", "")
                module_path = os.path.join(instance_modules_path, fname)
                try:
                    module_data = load_flow(module_path)
                    # Use the module content if it has a "content" key, otherwise use as-is
                    template = module_data.get("content", module_data)
                    
                    # Map common module names to expected logical names
                    logical_name = module_name
                    if "Broadcast" in module_name and "BroadcastModule" not in module_templates:
                        logical_name = "BroadcastModule"
                    elif "Emergency" in module_name and "Weather" in module_name and "Emergency-Weather Module" not in module_templates:
                        logical_name = "Emergency-Weather Module"
                    elif "SMS" in module_name and "SMS-Module" not in module_templates:
                        logical_name = "SMS-Module"
                    
                    if logical_name not in module_templates:
                        module_templates[logical_name] = template
                        print(f"[DeployStage] Loaded module from instances: {logical_name} <- {fname}")
                except Exception as e:
                    print(f"[DeployStage] WARNING: Failed to load module {fname}: {e}")

        modules_enabled = len(module_templates) > 0
        modules = None
        module_lookup: Dict[str, str] = {}
        module_params: Dict[str, str] = {}

        if modules_enabled:
            broadcast_template = module_templates.get("BroadcastModule")
            emergency_template = module_templates.get("Emergency-Weather Module")
            extra_modules = {
                name: template
                for name, template in module_templates.items()
                if name not in ("BroadcastModule", "Emergency-Weather Module")
            }

            # Build lex attribute params for modules
            alias_params = external.lex_alias_params
            lex_attribute_params: Dict[str, str] = {}
            for _bot_spec, alias_spec in iter_alias_specs_for_domain(domain_resources.slug):
                param_obj = alias_params.get(alias_spec.key)
                if not param_obj:
                    continue
                param_name = param_obj.parameter_name
                for attr in alias_spec.attribute_keys:
                    lex_attribute_params[attr] = param_name

            if broadcast_template and emergency_template:
                modules = ModulesStack(
                    self,
                    f"{stack_prefix}-modules",
                    stack_name=f"{stack_prefix}-connect-resources-modules",
                    project=project,
                    environment_name=environment_name,
                    connect_instance_arn=connect_instance_arn,
                    broadcast_module_template=broadcast_template,
                    emergency_module_template=emergency_template,
                    lambda_arns_by_name=lambda_stack.lambda_arns_by_name,
                    queue_arns=queues.queue_arns,
                    extra_modules=extra_modules,
                    lex_attribute_params=lex_attribute_params,
                )
                modules.add_dependency(external)
                modules.add_dependency(lambda_stack)
                modules.add_dependency(queues)

                module_lookup = modules.module_arns

                # Copy all module ARNs for direct name lookup
                module_params = dict(module_lookup)

                # Also add alias keys for backwards compatibility
                def _register_module_alias(template_name: str, alias_key: str) -> None:
                    path = module_lookup.get(template_name)
                    if path:
                        module_params[alias_key] = path

                for template_name, alias_key in (
                    ("BroadcastModule", "broadcast"),
                    ("BroadcastModule-OFT-Unclaimed-Property", "broadcast_oft"),
                    ("Emergency-Weather Module", "emergency"),
                    ("SMS-Module", "sms"),
                    ("OFT-CCU-ReferenceNumberModule", "reference"),
                    ("OFT-Unclaimed-Property-GetLetterID-Module", "letter"),
                ):
                    _register_module_alias(template_name, alias_key)

        # =================================================================
        # Step 10: Contact Flows Stack (depends on all above)
        # =================================================================
        # NOTE: Hours ARNs are now passed directly to ContactFlowsStack via hours_arns parameter
        # The old hours_params_for_flows SSM mapping is no longer needed

        # Build lex arn and attribute params
        alias_params = external.lex_alias_params
        lex_arn_params: Dict[str, str] = {}
        lex_attribute_params_flows: Dict[str, str] = {}
        for _bot_spec, alias_spec in iter_alias_specs_for_domain(domain_resources.slug):
            param_obj = alias_params.get(alias_spec.key)
            if not param_obj:
                continue
            param_name = param_obj.parameter_name
            for legacy in alias_spec.legacy_arns:
                if legacy:
                    lex_arn_params[legacy] = param_name
            for attr in alias_spec.attribute_keys:
                lex_attribute_params_flows[attr] = param_name

        vip_lambda_param_name = (
            lambda_stack.vip_lambda_param.parameter_name if lambda_stack.vip_lambda_param else None
        )
        zendesk_lambda_param_name = (
            lambda_stack.zendesk_lambda_param.parameter_name if lambda_stack.zendesk_lambda_param else None
        )

        # Load flow templates
        def _load_optional_flow(logical_name: str) -> Dict[str, Any] | None:
            relative_path = domain_resources.flow_files.get(logical_name)
            if not relative_path:
                return None
            abs_path = os.path.join(repo_root, relative_path)
            if not os.path.exists(abs_path):
                return None
            return load_flow(abs_path)

        ccu_json = _load_optional_flow("OCFO-CCU-MainFlow")
        ccu_cq_json = _load_optional_flow("OCFO-CCU-Customer-Queue")
        oft_json = _load_optional_flow("OCFO-OFT-Unclaimed-Property-Flow")
        oft_cq_json = _load_optional_flow("OCFO-OFT-Unclaimed-Property-Customer-Queue")
        sd_main_flow_template = _load_optional_flow("OCFO-OCIO-Service-Desk-Flow")
        sd_status_check_flow_template = _load_optional_flow("OCFO-OCIO-SD-SelfService-StatusCheck")
        sd_customer_queue_flow_template = _load_optional_flow("OCFO-Service-Desk-Customer-Queue")

        # Build extra flows from discovery
        extra_flows: Dict[str, tuple[Dict[str, Any], str, str | None]] = {}
        flow_origin_paths: Dict[str, str] = {}
        
        # Register flows loaded via _load_optional_flow in flow_origin_paths
        optional_flow_names = [
            "OCFO-CCU-MainFlow",
            "OCFO-CCU-Customer-Queue",
            "OCFO-OFT-Unclaimed-Property-Flow",
            "OCFO-OFT-Unclaimed-Property-Customer-Queue",
            "OCFO-OCIO-Service-Desk-Flow",
            "OCFO-OCIO-SD-SelfService-StatusCheck",
            "OCFO-Service-Desk-Customer-Queue",
        ]
        for flow_name in optional_flow_names:
            relative_path = domain_resources.flow_files.get(flow_name)
            if relative_path:
                flow_origin_paths[flow_name] = relative_path.replace("\\", "/")

        # Also load flows from resources/connect/instances/{instance}/flows
        instance_flows_path = os.path.join(repo_root, "resources", "connect", "instances", instance_folder, "flows")
        if os.path.isdir(instance_flows_path):
            for fname in os.listdir(instance_flows_path):
                if not fname.lower().endswith(".json"):
                    continue
                flow_name = os.path.splitext(fname)[0]
                flow_path = os.path.join(instance_flows_path, fname)
                try:
                    flow_data = load_flow(flow_path)
                    flow_type = flow_data.get("type", "CONTACT_FLOW")
                    if "customer" in flow_name.lower() and "queue" in flow_name.lower():
                        flow_type = "CUSTOMER_QUEUE"
                    extra_flows[flow_name] = (flow_data.get("content", flow_data), flow_type, None)
                    flow_origin_paths[flow_name] = f"resources/connect/instances/{instance_folder}/flows/{fname}"
                except Exception:
                    continue

        flows = ContactFlowsStack(
            self,
            f"{stack_prefix}-flows",
            stack_name=f"{stack_prefix}-connect-resources-flows",
            project=project,
            environment_name=environment_name,
            connect_instance_arn=connect_instance_arn,
            domain=domain_resources.slug,
            flow_origin_paths=flow_origin_paths,
            ccu_flow_template=ccu_json,
            ccu_customer_queue_flow_template=ccu_cq_json,
            oft_flow_template=oft_json,
            oft_customer_queue_flow_template=oft_cq_json,
            flow_features=profile.flow_features,
            hours_arns=hours.hours_arn_by_key,
            queue_arns=queues.queue_arns,
            module_arns=module_params,  # Already built from modules.module_arns
            inqueue_arn=inqueue.inqueue_flow_arn,
            lambda_arns_by_name=lambda_stack.lambda_arns_by_name,
            # Merge direct ARN tokens - LexBotsStack ARNs take precedence
            # Note: lex_bots.bot_alias_arns now includes Bedrock KB bots (with actual or placeholder ARNs)
            lex_arns={
                **lex_bots.bot_alias_arns,  # Direct ARN tokens from LexBotsStack (includes all bots)
            },
            sd_main_flow_template=sd_main_flow_template,
            sd_status_check_flow_template=sd_status_check_flow_template,
            sd_customer_queue_flow_template=sd_customer_queue_flow_template,
            extra_flows=extra_flows,
        )
        flows.add_dependency(hours)
        flows.add_dependency(queues)
        if modules:
            flows.add_dependency(modules)
        flows.add_dependency(inqueue)
        flows.add_dependency(lambda_stack)
        flows.add_dependency(external)
