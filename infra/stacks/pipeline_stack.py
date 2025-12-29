import aws_cdk as cdk
import importlib
import os
from aws_cdk import (
    Stack,
    pipelines as pipelines,
    aws_iam as iam,
    aws_s3 as s3,
    aws_ssm as ssm,
    aws_logs as logs,
    custom_resources as cr,
)

try:
    ProjectProfile = importlib.import_module("config.project_profiles").ProjectProfile
except ModuleNotFoundError:  # pragma: no cover - accommodate package import
    ProjectProfile = importlib.import_module("infra.config.project_profiles").ProjectProfile  # type: ignore
from .deploy_stage import DeployStage


class PipelineStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        project_profile: ProjectProfile,
        stack_prefix: str,
        domain: str,
        code_connection_arn: str,
        repository_full_name: str,
        branch_name: str,
        use_kms: bool,
        retain_connect_instance: bool,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Ensure the CodeBuild service-linked role exists (create-or-noop).
        # Some organizations restrict SLR creation; tolerate AccessDenied and continue if it already exists.
        ensure_cb_slr = cr.AwsCustomResource(
            self,
            "EnsureCodeBuildSlr",
            on_create=cr.AwsSdkCall(
                service="IAM",
                action="createServiceLinkedRole",
                parameters={"AWSServiceName": "codebuild.amazonaws.com"},
                physical_resource_id=cr.PhysicalResourceId.of("EnsureCodeBuildSlr"),
                ignore_error_codes_matching="AccessDenied|AccessDeniedException|EntityAlreadyExists|InvalidInput"
            ),
            install_latest_aws_sdk=False,
            policy=cr.AwsCustomResourcePolicy.from_statements([
                iam.PolicyStatement(
                    actions=[
                        "iam:CreateServiceLinkedRole",
                        "iam:GetRole",
                        "iam:ListRoles",
                    ],
                    resources=["*"]
                )
            ])
        )

        # Source from CodeStar/CodeConnections (GitHub)
        source = pipelines.CodePipelineSource.connection(
            repository_full_name,
            branch_name,
            connection_arn=code_connection_arn,
        )

        # Compose synth environment variables, conditionally adding KMS ARNs
        synth_env: dict[str, str] = {
            # Also propagate the CodeStar/CodeConnections ARN so app.py can synthesize
            "CODESTAR_CONNECTION_ARN": code_connection_arn,
            # Ensure repo/branch and identifiers are consistent during self-mutate
            "REPOSITORY_FULL_NAME": repository_full_name,
            "REPOSITORY_BRANCH": branch_name,
            "PROJECT": project,
            "ENVIRONMENT": environment_name,
            # CRITICAL: Must set DEPLOY_PIPELINES=true so app.py produces correct stack names
            "DEPLOY_PIPELINES": "true",
            # Network and local endpoints (used by stacks at synth time)
            "VPC_ID": os.getenv("VPC_ID", ""),
            "SUBNET_TYPE": os.getenv("SUBNET_TYPE", ""),
            "DDB_ENDPOINT": os.getenv("DDB_ENDPOINT", ""),
            "S3_ENDPOINT": os.getenv("S3_ENDPOINT", ""),
            # Our toggle for conditional KMS usage
            "USE_KMS": "true" if use_kms else "false",
            "RETAIN_CONNECT_INSTANCE": "true" if retain_connect_instance else "false",
        }
        account_id = self.account or cdk.Aws.ACCOUNT_ID
        region_name = self.region or cdk.Aws.REGION
        synth_env["AWS_ACCOUNT_ID"] = account_id
        synth_env["AWS_REGION"] = region_name
        if use_kms:
            # Propagate KMS ARNs to the synth environment only when enabled
            synth_env["S3_KMS_KEY_ARN"] = s3_kms_key_arn
            synth_env["DEFAULT_KMS_KEY_ARN"] = default_kms_key_arn
            # App.py expects per-instance variables like OTR_AWS_DEV_S3_KMS_KEY_ARN.
            # Mirror every *_S3_KMS_KEY_ARN / *_DEFAULT_KMS_KEY_ARN that is available
            # in the current process environment so the CodeBuild synth step has them.
            for key, value in os.environ.items():
                if not value:
                    continue
                upper_key = key.upper()
                if upper_key.endswith("_S3_KMS_KEY_ARN") or upper_key.endswith("_DEFAULT_KMS_KEY_ARN"):
                    synth_env[upper_key] = value
        # Always propagate existing Connect instance identifiers for every project/environment.
        # These env vars are required because the CoreStack no longer creates Connect instances.
        # Also propagate pre-created BasicQueue ARNs to avoid re-creating existing queues.
        for key, value in os.environ.items():
            if not value:
                continue
            upper_key = key.upper()
            if (
                upper_key.endswith("_CONNECT_INSTANCE_ID")
                or upper_key.endswith("_CONNECT_INSTANCE_ARN")
                or upper_key.endswith("_BASIC_QUEUE_ARN")
            ):
                synth_env[upper_key] = value

        synth = pipelines.CodeBuildStep(
            "Synth",
            input=source,
            commands=[
                "python -m venv .venv",
                ". .venv/bin/activate",
                "python -m pip install --upgrade pip",
                "cd infra",
                "pip install -r requirements.txt",
                "npm install -g aws-cdk@2",
                # Pass use_kms also via context for robustness (in addition to env)
                "cdk synth -c project=%s -c environment=%s -c use_kms=%s -c retain_connect_instance=%s"
                % (
                    project,
                    environment_name,
                    "true" if use_kms else "false",
                    "true" if retain_connect_instance else "false",
                ),
            ],
            primary_output_directory="infra/cdk.out",
            env=synth_env,
            role_policy_statements=[
                iam.PolicyStatement(
                    actions=[
                        # Allow CDK context lookups for VPC/subnets/SGs/Routes/etc.
                        "ec2:Describe*",
                        # Common lookups from SSM (parameters published by stacks)
                        "ssm:GetParameter",
                        "ssm:GetParameters",
                        "ssm:GetParametersByPath",
                        "ssm:DescribeParameters",
                    ],
                    resources=["*"],
                ),
            ],
        )

        pipeline_name = f"{project}-{environment_name}-pipeline"
        pipeline = pipelines.CodePipeline(
            self,
            "Pipeline",
            synth=synth,
            pipeline_name=pipeline_name,
            self_mutation=False,  # prevent endless Build⇄UpdatePipeline churn; update pipeline via explicit deploy
        )
        # Ensure pipeline waits for SLR attempt (or graceful noop)
        pipeline.node.add_dependency(ensure_cb_slr)

        # Best-effort: discover the artifacts bucket created by CDK Pipelines and
        # make it easier to clean up during stack deletion by:
        #  - Publishing its name to SSM so destroy scripts can empty/delete it
        #  - Applying a DESTROY removal policy (bucket will still require emptying)
        try:
            # Implementation note:
            # pipelines.CodePipeline exposes the underlying CodePipeline via the
            # "pipeline" property in Python. That object (aws_codepipeline.Pipeline)
            # has an "artifact_bucket" of type s3.IBucket.
            artifacts_bucket = None  # type: ignore[var-annotated]
            if hasattr(pipeline, "pipeline") and hasattr(pipeline.pipeline, "artifact_bucket"):
                artifacts_bucket = pipeline.pipeline.artifact_bucket  # type: ignore[assignment]
            elif hasattr(pipeline, "code_pipeline") and hasattr(pipeline.code_pipeline, "artifact_bucket"):
                # Fallback for older typings
                artifacts_bucket = pipeline.code_pipeline.artifact_bucket  # type: ignore[assignment]

            if artifacts_bucket is not None:
                # Apply a delete policy so the bucket is not retained by default.
                # Note: This does not auto-empty; our destroy script handles that.
                try:
                    artifacts_bucket.apply_removal_policy(cdk.RemovalPolicy.DESTROY)  # type: ignore[attr-defined]
                except Exception:
                    pass

                # If this bucket is a concrete Bucket (not just IBucket), also set the
                # L1 DeletionPolicy as a hint to CloudFormation.
                try:
                    default_child = getattr(artifacts_bucket.node, "default_child", None)  # type: ignore[attr-defined]
                    if isinstance(default_child, s3.CfnBucket):
                        default_child.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.DELETE
                        default_child.add_override("UpdateReplacePolicy", "Delete")
                except Exception:
                    pass

                # Publish its name to SSM to make teardown scripts deterministic
                ssm.StringParameter(
                    self,
                    "PipelineArtifactsBucketNameParam",
                    parameter_name=f"/connect/{project}/{environment_name}/pipeline/artifacts-bucket",
                    string_value=artifacts_bucket.bucket_name,  # type: ignore[arg-type]
                )
        except Exception:
            # Do not fail synthesis if introspection above changes between CDK versions
            pass

        # =====================================================================
        # Single Stage Deployment with Proper Dependencies
        # =====================================================================
        # Stack dependencies within DeployStage ensure proper ordering:
        # 1. DynamoDB → Lambda → Lex → Hours → Queues → Modules → Flows
        # 2. ARNs are passed directly via CDK tokens (no SSM placeholders)
        # 3. CloudFormation resolves cross-stack references at deploy time
        # =====================================================================
        deploy = DeployStage(
            self,
            f"{stack_prefix}-deploy",
            project=project,
            environment_name=environment_name,
            stack_prefix=stack_prefix,
            domain=domain,
            project_profile=project_profile,
            env=cdk.Environment(account=self.account, region=self.region),
            use_kms=use_kms,
            retain_connect_instance=retain_connect_instance,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )
        pipeline.add_stage(deploy)

        # cdk-nag entirely removed per project preference
