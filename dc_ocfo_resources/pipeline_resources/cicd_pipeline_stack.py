# --------------------------------------------------------------------------------
#     AWS CDK Stack to define the CI/CD pipeline for Amazon Connect infrastructure.
#
#     This stack configures three separate pipelines for dev, stage, and prod
#     environments, determined by branch names: 'dev', 'stage', and 'main'.
#
#     Key features:
#     - Retrieves secrets store values for configuration.
#     - Defines Lambda function and API Gateway for webhook handling.
#     - Creates CodePipeline pipelines with synth steps using Bitbucket source connection.
#     - Adds deployment stages for both the Connect instance and resource stacks.
#     - Includes role and permission policies required for builds and deployments.
#
#     The pipelines support cross-account deployments (stage and prod) and manual approvals.
# --------------------------------------------------------------------------------

import os, json, boto3, logging
from aws_cdk import (
    Stack,
    pipelines as pipelines,
    aws_iam as iam,
    aws_sns as sns,
    RemovalPolicy as RemovalPolicy,
    aws_sns_subscriptions as subs,
    aws_ssm as ssm,
    aws_ec2 as ec2,
    aws_s3 as s3,
    RemovalPolicy as RemovalPolicy_,
    aws_lambda as lambda_,
    Duration,
    aws_apigateway as apigateway,
)
from constructs import Construct
# from .resources.pipeline_stages.connect_instance_deploy import InstanceDeployStage
# from .resources.pipeline_stages.connect_resources_deploy import (
#     ConnectResourceDeployStage,
# )

class ConnectPipeline(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # --------- Environment Variables ---------

        project = f"dc-ocfo"
        connect_secret_name = f"{project}-secret-github-dev"
        region = os.getenv("AWS_REGION", "us-east-1")

        # ------------------------------------------

        # Initialize the Secrets Manager client
        client = boto3.client("secretsmanager", region_name=region)

        # Fetch the secret value from Secrets Manager
        try:
            response = client.get_secret_value(SecretId=connect_secret_name)
            secret = json.loads(response["SecretString"])
            secret_available = True
        except client.exceptions.ResourceNotFoundException:
            secret_available = False

        # Extract variables from the secret or use local .env values if secret not available
        if secret_available:
            dev_account_number = secret.get("DEV_ACCOUNT_NUMBER")
            # stage_account_number = secret.get("STAGE_ACCOUNT_NUMBER")
            # prod_account_number = secret.get("PROD_ACCOUNT_NUMBER")
        else:
            dev_account_number = os.getenv("DEV_ACCOUNT_NUMBER")

        # Initialize variables with default values
        repo_connection_arn = "arn:aws:codeconnections:us-east-1:396913714046:connection/7e21d40c-d8cf-42ab-8f4b-7712ef1e7eb2"
        connect_repo_name = f"Ocio_Aws_Connect"


        # ---------------- AWS Pipeline -----------------


        # Add custom policy statement directly to the role
        build_stage = iam.PolicyStatement(
            effect=iam.Effect.ALLOW,
            actions=[
                "iam:UpdateRoleDescription",
                "iam:CreateRole",
                "iam:DeleteRole",
                "iam:UpdateRole",
                "iam:AttachRolePolicy",
                "iam:GetRole",
                "iam:PassRole",
                "secretsmanager:UpdateSecret",
                "secretsmanager:PutSecretValue",
                "secretsmanager:CreateSecret",
                "secretsmanager:GetSecretValue",
                "secretsmanager:ListSecrets",
                "sts:AssumeRole",
                "s3:*",
            ],
            resources=[
                "*"
            ],
        )

        # Configure CodeBuild Defaults.
        code_build_defaults = pipelines.CodeBuildOptions(role_policy=[build_stage])

        # ------------ Dev Environment Pipeline ------------
        dev_pipeline = pipelines.CodePipeline(
            self,
            "DevConnectPipeline",
            pipeline_name=f"{project}-connect-pipeline-dev",
            synth_code_build_defaults=code_build_defaults,
            synth=pipelines.ShellStep(
                "Synth",
                input=pipelines.CodePipelineSource.connection(
                    connect_repo_name,
                    "dev",
                    connection_arn=repo_connection_arn,
                ),
                commands=[
                    "npm install -g aws-cdk",
                    "pip install -r requirements.txt",
                    "cdk synth",
                ],
                env={"CODE_BRANCH": "dev", "ACCOUNT_NUMBER": dev_account_number},
            ),
        )

        # dev_instance_deploy = InstanceDeployStage(
        #     self,
        #     "DevInstanceDeploy",
        #     branch_name="dev",  # Force dev branch for dev pipeline
        #     region=region,
        #     env={"account": dev_account_number},
        # )

        # dev_pipeline.add_stage(dev_instance_deploy)

        # dev_resource_deploy = ConnectResourceDeployStage(
        #     self,
        #     "DevResourceDeploy",
        #     branch_name="dev",  # Force dev branch for dev pipeline
        #     region=region,
        #     env={"account": dev_account_number},
        # )

        # dev_pipeline.add_stage(dev_resource_deploy)

        ## ------------ Stage Environment Pipeline ------------
        # stage_pipeline = pipelines.CodePipeline(
        #     self,
        #     "StageConnectPipeline",
        #     pipeline_name=f"{project}-connect-pipeline-stage",
        #     synth_code_build_defaults=code_build_defaults,
        #     self_mutation=False,
        #     cross_account_keys=True,
        #     synth=pipelines.ShellStep(
        #         "Synth",
        #         input=pipelines.CodePipelineSource.connection(
        #             connect_repo_name,
        #             "stage",
        #             connection_arn=repo_connection_arn,
        #         ),
        #         commands=[
        #             "npm install -g aws-cdk",
        #             "pip install -r requirements.txt",
        #             "cdk synth",
        #         ],
        #         # Set environment variables to be used in CodeBuild
        #         env={
        #             "CODE_BRANCH": "stage",
        #             "ACCOUNT_NUMBER": stage_account_number,
        #         },
        #     ),
        # )

        # stage_instance_deploy = InstanceDeployStage(
        #     self,
        #     "StageInstanceDeploy",
        #     branch_name="stage",
        #     region=region,
        #     env={"account": stage_account_number},
        # )

        # stage_pipeline.add_stage(
        #     stage_instance_deploy, pre=[pipelines.ManualApprovalStep("PromoteToStage")]
        # )

        # stage_resource_deploy = ConnectResourceDeployStage(
        #     self,
        #     "stageResourceDeploy",
        #     branch_name="stage",
        #     region=region,
        #     env={"account": stage_account_number},
        # )

        # stage_pipeline.add_stage(
        #     stage_resource_deploy, pre=[pipelines.ManualApprovalStep("PromoteToStage")]
        # )

        # # ------------ Prod Environment Pipeline ------------
        # prod_pipeline = pipelines.CodePipeline(
        #     self,
        #     "ProdConnectPipeline",
        #     pipeline_name=f"{project}-connect-pipeline-prod",
        #     self_mutation=False,
        #     cross_account_keys=True,
        #     synth_code_build_defaults=code_build_defaults,
        #     synth=pipelines.ShellStep(
        #         "Synth",
        #         input=pipelines.CodePipelineSource.connection(
        #             connect_repo_name,
        #             "main",
        #             connection_arn=repo_connection_arn,
        #         ),
        #         commands=[
        #             "npm install -g aws-cdk",
        #             "pip install -r requirements.txt",
        #             "cdk synth",
        #         ],
        #         env={
        #             "CODE_BRANCH": "main",
        #             "ACCOUNT_NUMBER": prod_account_number,
        #         },
        #     ),
        # )
        # # Skipping
        # # prod_instance_deploy = InstanceDeployStage(
        # #     self,
        # #     "ProdInstanceDeploy",
        # #     branch_name=os.environ.get("CODE_BRANCH"),
        # #     region=region,
        # #     env={"account": prod_account_number},
        # # )

        # # prod_pipeline.add_stage(
        # #     prod_instance_deploy, pre=[pipelines.ManualApprovalStep("PromoteToProd")]
        # # )

        # prod_resource_deploy = ConnectResourceDeployStage(
        #     self,
        #     "prodResourceDeploy",
        #     branch_name="main",
        #     region=region,
        #     env={"account": prod_account_number},
        # )

        # prod_pipeline.add_stage(
        #     prod_resource_deploy, pre=[pipelines.ManualApprovalStep("PromoteToProd")]
        # )
