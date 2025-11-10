import json
import os
from typing import Any, Dict

import aws_cdk as cdk
from aws_cdk import Stage, Environment

from .core_stack import CoreStack
from .hours_stack import HoursStack
from .queues_stack import QueuesStack
from .modules_stack import ModulesStack
from .inqueue_flow_stack import InQueueFlowStack
from .contact_flows_stack import ContactFlowsStack
from .dynamodb_stack import DynamoDbStack
from .lambda_stack import LambdaStack
from .external_refs_stack import ExternalRefsStack


class DeployStage(Stage):
    def __init__(
        self,
        scope: cdk.App,
        id: str,
        *,
        project: str,
        environment_name: str,
        use_kms: bool,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        def load_flow(path: str) -> Dict[str, Any]:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)

        # Core
        core = CoreStack(
            self,
            f"{project}-{environment_name}-core",
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )

        # Hours
        hours = HoursStack(
            self,
            f"{project}-{environment_name}-hours",
            project=project,
            environment_name=environment_name,
            # Use literal SSM parameter path to avoid CFN Parameter Default intrinsics
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
        )
        hours.add_dependency(core)

        # Queues
        queues = QueuesStack(
            self,
            f"{project}-{environment_name}-queues",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            ccu_hours_of_operation_arn=hours.ccu_hours.attr_hours_of_operation_arn,
            oft_hours_of_operation_arn=hours.oft_hours.attr_hours_of_operation_arn,
            ocio_hours_of_operation_arn=hours.ocio_hours.attr_hours_of_operation_arn,
        )
        queues.add_dependency(core)
        # Ensure queues are created after hours so the SSM param exists
        queues.add_dependency(hours)

        # Load module templates from repo
        modules_dir = os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows", "modules")
        broadcast_template = load_flow(os.path.join(modules_dir, "BroadcastModule.json"))
        emergency_template = load_flow(os.path.join(modules_dir, "Emergency-Weather Module.json"))

        # Modules
        modules = ModulesStack(
            self,
            f"{project}-{environment_name}-modules",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            broadcast_module_template=broadcast_template,
            emergency_module_template=emergency_template,
        )
        modules.add_dependency(core)

        # In-queue
        inqueue = InQueueFlowStack(
            self,
            f"{project}-{environment_name}-inqueue",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
        )
        inqueue.add_dependency(core)

        # External references (existing resources published to SSM)
        # Load SAMPLE Survey flow template
        survey_template = load_flow(os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows", "SAMPLE-Survey.json"))

        external = ExternalRefsStack(
            self,
            f"{project}-{environment_name}-external-refs",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            survey_template=survey_template,
            use_kms=use_kms,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )
        external.add_dependency(core)

        # DynamoDB (for Lambda usage)
        ddb = DynamoDbStack(
            self,
            f"{project}-{environment_name}-ddb",
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            default_kms_key_arn=default_kms_key_arn,
        )
        ddb.add_dependency(core)

        # Lambda inside VPC (imported), with bundling and env vars
        lambda_stack = LambdaStack(
            self,
            f"{project}-{environment_name}-lambda",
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
        )
        lambda_stack.add_dependency(ddb)
        lambda_stack.add_dependency(core)

        # Contact flows
        base_dir = os.path.join(os.path.dirname(__file__), "..", "..", "connect_flows")
        ccu_json = load_flow(os.path.join(base_dir, "OCFO-CCU-MainFlow.json"))
        ccu_cq_json = load_flow(os.path.join(base_dir, "OCFO-CCU-Customer-Queue.json"))
        oft_json = load_flow(os.path.join(base_dir, "OCFO-OFT-Unclaimed-Property-Flow.json"))
        oft_cq_json = load_flow(os.path.join(base_dir, "OCFO-OFT-Unclaimed-Property-Customer-Queue.json"))

        flows = ContactFlowsStack(
            self,
            f"{project}-{environment_name}-flows",
            project=project,
            environment_name=environment_name,
            connect_instance_arn_ssm_param=f"/connect/{project}/{environment_name}/instance/arn",
            ccu_flow_template=ccu_json,
            ccu_customer_queue_flow_template=ccu_cq_json,
            oft_flow_template=oft_json,
            oft_customer_queue_flow_template=oft_cq_json,
            hours_params={
                # Contact flow JSON expects HoursOfOperationId (resource ID), not ARN
                # CCU main flow should use OCIO hours per requirement
                "ccu": f"/connect/{project}/{environment_name}/hours/ocio/id",
                "oft": f"/connect/{project}/{environment_name}/hours/oft/id",
            },
            queue_params=queues.queue_param_names,
            module_params={
                "broadcast": f"/connect/{project}/{environment_name}/module/broadcast",
                "emergency": f"/connect/{project}/{environment_name}/module/emergency",
            },
            inqueue_param=f"/connect/{project}/{environment_name}/flow/inqueue",
            lambda_arn_param=lambda_stack.lambda_arn_param.parameter_name,
            lex_params={
                # Keys used for replacement cues in JSON or attributes
                "arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW": external.lex_oft_menu_alias_param.parameter_name,
                "arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV": external.lex_ccu_faq_alias_param.parameter_name,
                # Attribute override key for CCU main menu
                "lex_ccu_main_menu": external.lex_ccu_main_menu_param.parameter_name,
                # Attribute override key for CCU main menu (Spanish)
                "lex_ccu_main_menu_es": external.lex_ccu_main_menu_es_param.parameter_name,
                # Also expose param names for attribute injection
                "lex_oft_menu_alias": external.lex_oft_menu_alias_param.parameter_name,
            },
            prompt_shortmusic_param=external.prompt_shortmusic_param.parameter_name,
            # Always inject Wisdom assistant param; when USE_KMS=false we create a minimal Assistant without KB.
            wisdom_assistant_param=external.wisdom_assistant_param.parameter_name,
            survey_flow_param=external.survey_flow_param.parameter_name,
            # Service Desk (OCIO) flows and params
            sd_main_flow_template=load_flow(os.path.join(base_dir, "OCFO_OCIO_Service Desk_Flow.json")),
            sd_status_check_flow_template=load_flow(os.path.join(base_dir, "OCFO_OCIO_SD_SelfService_StatusCheck.json")),
            sd_customer_queue_flow_template=load_flow(os.path.join(base_dir, "OCFO-Service Desk-Customer-Queue.json")),
            ocio_hours_id_param=f"/connect/{project}/{environment_name}/hours/ocio/id",
            vip_lambda_param=lambda_stack.vip_lambda_param.parameter_name,
            zendesk_lambda_param=lambda_stack.zendesk_lambda_param.parameter_name,
            lex_sd_main_menu_param=external.lex_sd_main_menu_param.parameter_name,
        )
        flows.add_dependency(hours)
        flows.add_dependency(queues)
        flows.add_dependency(modules)
        flows.add_dependency(inqueue)
        flows.add_dependency(lambda_stack)
        flows.add_dependency(external)

        # Service Desk flows are now deployed within ContactFlowsStack


