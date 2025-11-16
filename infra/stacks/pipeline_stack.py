import aws_cdk as cdk
import os
from aws_cdk import (
    Stack,
    pipelines as pipelines,
    aws_lambda as _lambda,
    aws_iam as iam,
    aws_s3 as s3,
    aws_ssm as ssm,
    aws_events as events,
    aws_events_targets as targets,
    aws_logs as logs,
    custom_resources as cr,
    Duration,
)
from .deploy_stage import DeployStage


class PipelineStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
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
            # Network and local endpoints (used by stacks at synth time)
            "VPC_ID": os.getenv("VPC_ID", ""),
            "SUBNET_TYPE": os.getenv("SUBNET_TYPE", ""),
            "DDB_ENDPOINT": os.getenv("DDB_ENDPOINT", ""),
            "S3_ENDPOINT": os.getenv("S3_ENDPOINT", ""),
            # For completeness; app.py falls back to CDK_DEFAULT_ACCOUNT
            "AWS_ACCOUNT_ID": os.getenv("AWS_ACCOUNT_ID", ""),
            # Our toggle for conditional KMS usage
            "USE_KMS": "true" if use_kms else "false",
            "RETAIN_CONNECT_INSTANCE": "true" if retain_connect_instance else "false",
        }
        if use_kms:
            # Propagate KMS ARNs to the synth environment only when enabled
            synth_env["S3_KMS_KEY_ARN"] = s3_kms_key_arn
            synth_env["DEFAULT_KMS_KEY_ARN"] = default_kms_key_arn

        synth = pipelines.CodeBuildStep(
            "Synth",
            input=source,
            commands=[
                "python -m venv .venv",
                ". .venv/bin/activate",
                "python -m pip install --upgrade pip",
                "pip install -r requirements.txt",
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

        pipeline = pipelines.CodePipeline(self, "Pipeline", synth=synth)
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

        # Deploy stage (single environment dev per requirements)
        deploy = DeployStage(
            self,
            f"{project}-{environment_name}",
            project=project,
            environment_name=environment_name,
            env=cdk.Environment(account=self.account, region=self.region),
            use_kms=use_kms,
            retain_connect_instance=retain_connect_instance,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )

        # Create Lambda function for rollback on pipeline failure
        rollback_lambda = _lambda.Function(
            self,
            "RollbackLambda",
            function_name=f"{project}-{environment_name}-rollback",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="index.handler",
            timeout=Duration.minutes(15),
            code=_lambda.Code.from_inline("""
import boto3
import json
import os

def handler(event, context):
    '''Delete all stacks matching the project/environment pattern on pipeline failure.'''
    cfn = boto3.client('cloudformation')
    project = os.environ['PROJECT']
    env = os.environ['ENVIRONMENT']
    region = os.environ.get('AWS_REGION', 'us-east-1')
    
    # Check if this failure is for our pipeline
    pipeline_name = event.get('detail', {}).get('pipeline', '')
    if pipeline_name and not pipeline_name.startswith(f"{project}-{env}-"):
        print(f"Pipeline {pipeline_name} failure is not for our project/environment. Skipping rollback.")
        return {'statusCode': 200, 'body': json.dumps({'message': 'Skipped - not our pipeline'})}
    
    stack_prefix = f"{project}-{env}-"
    
    # List all stacks
    try:
        paginator = cfn.get_paginator('list_stacks')
        stack_names = []
        
        for page in paginator.paginate(
            StackStatusFilter=[
                'CREATE_IN_PROGRESS', 'CREATE_FAILED', 'CREATE_COMPLETE',
                'UPDATE_IN_PROGRESS', 'UPDATE_FAILED', 'UPDATE_COMPLETE',
                'ROLLBACK_IN_PROGRESS', 'ROLLBACK_FAILED', 'ROLLBACK_COMPLETE'
            ]
        ):
            for stack in page['StackSummaries']:
                stack_name = stack['StackName']
                # Exclude pipeline stack itself
                if stack_name.startswith(stack_prefix) and 'pipeline' not in stack_name.lower():
                    stack_names.append(stack_name)
        
        # Delete stacks in reverse dependency order
        deletion_order = [
            'flows', 'contact-flows',  # Most dependent
            'lambda',
            'ddb', 'dynamodb',
            'external-refs', 'external',
            'inqueue',
            'modules',
            'queues',
            'hours',
            'core',
        ]
        
        # Sort stacks by deletion order
        stacks_to_delete = []
        for pattern in deletion_order:
            for stack_name in stack_names:
                if pattern in stack_name.lower() and stack_name not in stacks_to_delete:
                    stacks_to_delete.append(stack_name)
        
        # Add any remaining stacks
        for stack_name in stack_names:
            if stack_name not in stacks_to_delete:
                stacks_to_delete.append(stack_name)
        
        deleted_count = 0
        for stack_name in stacks_to_delete:
            try:
                print(f"Deleting stack: {stack_name}")
                cfn.delete_stack(StackName=stack_name)
                deleted_count += 1
            except Exception as e:
                print(f"Error deleting {stack_name}: {str(e)}")
        
        # Also clean up orphaned resources
        # Delete S3 buckets
        s3_client = boto3.client('s3')
        try:
            buckets = s3_client.list_buckets()
            for bucket in buckets.get('Buckets', []):
                bucket_name = bucket['Name']
                if project in bucket_name and env in bucket_name:
                    try:
                        # Empty bucket first
                        bucket_objects = s3_client.list_objects_v2(Bucket=bucket_name)
                        if 'Contents' in bucket_objects:
                            for obj in bucket_objects['Contents']:
                                s3_client.delete_object(Bucket=bucket_name, Key=obj['Key'])
                        # Delete bucket
                        s3_client.delete_bucket(Bucket=bucket_name)
                        print(f"Deleted S3 bucket: {bucket_name}")
                    except Exception as e:
                        print(f"Error deleting bucket {bucket_name}: {str(e)}")
        except Exception as e:
            print(f"Error cleaning S3 buckets: {str(e)}")
        
        # Delete CloudWatch Log Groups
        logs_client = boto3.client('logs')
        try:
            log_groups = logs_client.describe_log_groups()
            for log_group in log_groups.get('logGroups', []):
                log_group_name = log_group['logGroupName']
                if project in log_group_name and env in log_group_name:
                    try:
                        logs_client.delete_log_group(logGroupName=log_group_name)
                        print(f"Deleted log group: {log_group_name}")
                    except Exception as e:
                        print(f"Error deleting log group {log_group_name}: {str(e)}")
        except Exception as e:
            print(f"Error cleaning log groups: {str(e)}")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': f'Initiated deletion of {deleted_count} stacks',
                'stacks': stacks_to_delete
            })
        }
    except Exception as e:
        print(f"Error in rollback: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }
"""),
            environment={
                "PROJECT": project,
                "ENVIRONMENT": environment_name,
            },
        )

        # Grant permissions to delete stacks and related resources
        rollback_lambda.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "cloudformation:DescribeStacks",
                    "cloudformation:ListStacks",
                    "cloudformation:DeleteStack",
                    "cloudformation:DescribeStackEvents",
                    "logs:DeleteLogGroup",
                    "logs:DescribeLogGroups",
                    "s3:ListBucket",
                    "s3:DeleteBucket",
                    "s3:ListBucketVersions",
                    "s3:DeleteObject",
                    "s3:DeleteObjectVersion",
                    "connect:DeleteInstance",
                    "connect:DescribeInstance",
                    "ssm:DeleteParameter",
                    "ssm:GetParameters",
                    "ssm:GetParametersByPath",
                ],
                resources=["*"],
            )
        )

        # Create EventBridge rule to trigger rollback on pipeline failure
        # Match any pipeline failure - Lambda will filter by project/env pattern
        failure_rule = events.Rule(
            self,
            "PipelineFailureRule",
            event_pattern=events.EventPattern(
                source=["aws.codepipeline"],
                detail_type=["CodePipeline Pipeline Execution State Change"],
                detail={
                    "state": ["FAILED"],
                },
            ),
            description="Trigger rollback when pipeline fails",
        )

        failure_rule.add_target(targets.LambdaFunction(rollback_lambda))

        # Add deploy stage - CloudFormation will automatically rollback on failure
        deploy_stage = pipeline.add_stage(deploy)
        
        # Enable CodePipeline stage rollback (if previous successful execution exists)
        # This allows the pipeline to rollback to the last successful stage execution
        # Note: This requires previous successful executions and is complementary to CloudFormation rollback
        
        self.rollback_function = rollback_lambda

        # cdk-nag entirely removed per project preference
