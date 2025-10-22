#!/usr/bin/env python3
# --------------------------------------------------------------------------------
#     Entry point for the AWS CDK application.
#
#     This script initializes and synthesizes the ConnectPipeline stack used to
#     deploy the Amazon Connect infrastructure.
#
#     Key Responsibilities:
#     - Retrieves environment configuration (e.g., account number) from AWS Secrets Manager.
#     - Sets the deployment region and environment for the CDK stack.
#     - Initializes the CDK App and synthesizes the pipeline stack.
#
#     The pipeline supports Bitbucket integration and is designed for a multi-stage
#     deployment workflow (dev, stage, prod).
# --------------------------------------------------------------------------------

#!/usr/bin/env python3
import os
import json
import boto3
import aws_cdk as cdk
from dc_ocfo_resources.pipeline_resources.cicd_pipeline_stack import ConnectPipeline # type: ignore


# --------- Environment Variables ---------
project = f"dc-ocfo"
connect_secret_name = f"{project}-secret-bitbucket-dev"
region = os.getenv("AWS_REGION", "us-east-1")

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


app = cdk.App()
connect_cicd_pipeline_stack = ConnectPipeline(
    app,
    "ConnectPipeline",
    env={"account": dev_account_number, "region": region},
)

app.synth()
