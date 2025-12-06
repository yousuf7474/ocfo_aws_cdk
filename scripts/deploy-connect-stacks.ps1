# PowerShell script to deploy Connect core stacks (instances only) with environment variables
# Set common environment variables
# Helper to avoid overwriting values that are injected by CodeBuild/CodePipeline
function Set-EnvDefault {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Name,
        [string] $DefaultValue = ""
    )

    $current = [System.Environment]::GetEnvironmentVariable($Name, "Process")
    if ([string]::IsNullOrWhiteSpace($current)) {
        Set-Item -Path "Env:$Name" -Value $DefaultValue
    }
}

# Core deployment toggles
Set-EnvDefault -Name "ENVIRONMENT" -DefaultValue "test"
Set-EnvDefault -Name "USE_KMS" -DefaultValue "true"
Set-EnvDefault -Name "RETAIN_CONNECT_INSTANCE" -DefaultValue "true"
Set-EnvDefault -Name "DEPLOY_PIPELINES" -DefaultValue "false"  # Set to "true" to deploy CodePipelines instead of direct core stacks
Set-EnvDefault -Name "AWS_PROFILE" -DefaultValue "ocfo_test"
# Optional networking overrides for LambdaStack (leave blank if not needed)
Set-EnvDefault -Name "VPC_ID" -DefaultValue "vpc-0b23348fb44d73f9e"
Set-EnvDefault -Name "SUBNET_TYPE" -DefaultValue ""
Set-EnvDefault -Name "DDB_ENDPOINT" -DefaultValue ""
Set-EnvDefault -Name "S3_ENDPOINT" -DefaultValue ""
# Set AWS account and region
Set-EnvDefault -Name "AWS_ACCOUNT_ID" -DefaultValue "647132523552"
Set-EnvDefault -Name "AWS_REGION" -DefaultValue "us-east-1"
Set-EnvDefault -Name "CDK_DEFAULT_ACCOUNT" -DefaultValue $env:AWS_ACCOUNT_ID
Set-EnvDefault -Name "CDK_DEFAULT_REGION" -DefaultValue $env:AWS_REGION

# Pipeline deployments require repository metadata
# (Ignored when DEPLOY_PIPELINES=false but kept here so `cdk synth` always has them.)
Set-EnvDefault -Name "CODESTAR_CONNECTION_ARN" -DefaultValue "arn:aws:codeconnections:us-east-1:647132523552:connection/6e97110f-d140-41fa-b8d5-71789cdb95fc"
Set-EnvDefault -Name "REPOSITORY_FULL_NAME" -DefaultValue "OCFO/Ocio_Aws_Connect"
Set-EnvDefault -Name "REPOSITORY_BRANCH" -DefaultValue "test"

# Set KMS keys for OTR instance
Set-EnvDefault -Name "OTR_AWS_TEST_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/de49148d-bd92-4340-9ddd-864f40c9eb29"
Set-EnvDefault -Name "OTR_AWS_TEST_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/0465b6a9-86ca-4720-958f-b0940c825521"

# Set KMS keys for OFOS instance
Set-EnvDefault -Name "OFOS_AWS_TEST_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/2b7325eb-8428-4901-add3-26eb18ada43b"
Set-EnvDefault -Name "OFOS_AWS_TEST_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/a9e736f1-cd7c-4ba1-be51-355e1d43d2a1"

# Set KMS keys for OFT instance
Set-EnvDefault -Name "OFT_AWS_TEST_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/8d06f4d3-fc10-45df-9e64-961059f44eae"
Set-EnvDefault -Name "OFT_AWS_TEST_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/6a187304-bad7-4d9a-9b24-75e6f9d5618f"

# Set KMS keys for OCIO instance
Set-EnvDefault -Name "OCIO_AWS_TEST_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/cdf2375d-caea-4571-af1c-623ce31c62c1"
Set-EnvDefault -Name "OCIO_AWS_TEST_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/f2a5f8d3-9cdd-4db2-8ec5-b693b419d854"

# Existing Amazon Connect instances (required: CoreStack no longer creates instances)
Set-EnvDefault -Name "OFOS_AWS_TEST_CONNECT_INSTANCE_ID" -DefaultValue "8ffcbeac-c0ab-4657-9a30-bd8ec06fcd82"
Set-EnvDefault -Name "OFOS_AWS_TEST_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/8ffcbeac-c0ab-4657-9a30-bd8ec06fcd82"

Set-EnvDefault -Name "OTR_AWS_TEST_CONNECT_INSTANCE_ID" -DefaultValue "1f2fbee1-b173-4678-95ee-a3cbeefbafe8"
Set-EnvDefault -Name "OTR_AWS_TEST_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/1f2fbee1-b173-4678-95ee-a3cbeefbafe8"

Set-EnvDefault -Name "OCIO_AWS_TEST_CONNECT_INSTANCE_ID" -DefaultValue "e535f117-c500-4112-a206-4c805ed3515e"
Set-EnvDefault -Name "OCIO_AWS_TEST_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/e535f117-c500-4112-a206-4c805ed3515e"

Set-EnvDefault -Name "OFT_AWS_TEST_CONNECT_INSTANCE_ID" -DefaultValue "02a52970-db5f-4dcc-99d6-6f5cd7567799"
Set-EnvDefault -Name "OFT_AWS_TEST_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/02a52970-db5f-4dcc-99d6-6f5cd7567799"

# Pre-created BasicQueue ARNs (re-use existing queues instead of creating new ones)
Set-EnvDefault -Name "OFOS_AWS_TEST_BASIC_QUEUE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/8ffcbeac-c0ab-4657-9a30-bd8ec06fcd82/queue/f99387ee-000d-4b0b-879c-30aa259487c1"
Set-EnvDefault -Name "OFT_AWS_TEST_BASIC_QUEUE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/02a52970-db5f-4dcc-99d6-6f5cd7567799/queue/d1564df8-5f0d-4be1-bc3a-df4c0791eac2"
Set-EnvDefault -Name "OCIO_AWS_TEST_BASIC_QUEUE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/e535f117-c500-4112-a206-4c805ed3515e/queue/94d48b30-7acd-42c3-9deb-e0f658162ea5"
Set-EnvDefault -Name "OTR_AWS_TEST_BASIC_QUEUE_ARN" -DefaultValue "arn:aws:connect:us-east-1:647132523552:instance/1f2fbee1-b173-4678-95ee-a3cbeefbafe8/queue/6584bf59-733b-489e-9741-809313797f03"

# Navigate to infra directory
Set-Location -Path "infra"

# Clear cached CDK context before any synth/lookup happens
Write-Host "Clearing cached CDK context..." -ForegroundColor Green
cdk context --clear --profile $env:AWS_PROFILE | Out-Null
if (Test-Path "cdk.context.json") {
    Remove-Item -Force "cdk.context.json"
}

# Install dependencies if needed
Write-Host "Installing Python dependencies..." -ForegroundColor Green
python -m pip install -r requirements.txt

# Install CDK globally if not already installed
Write-Host "Checking CDK installation..." -ForegroundColor Green
npm list -g aws-cdk@2 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing AWS CDK..." -ForegroundColor Yellow
    npm install -g aws-cdk@2
}

# Bootstrap CDK (only needed once per account/region)
Write-Host "Bootstrapping CDK (if needed)..." -ForegroundColor Green
cdk bootstrap aws://$env:AWS_ACCOUNT_ID/$env:AWS_REGION --profile $env:AWS_PROFILE
if ($LASTEXITCODE -ne 0) {
    throw "cdk bootstrap failed"
}

$contextArgs = @(
    "-c", "environment=$env:ENVIRONMENT",
    "-c", "use_kms=$env:USE_KMS",
    "-c", "retain_connect_instance=$env:RETAIN_CONNECT_INSTANCE",
    "-c", "deploy_pipelines=$env:DEPLOY_PIPELINES"
)

Write-Host "Synthesizing CDK app (DeployStage + supporting stacks)..." -ForegroundColor Green
cdk synth @contextArgs --profile $env:AWS_PROFILE
if ($LASTEXITCODE -ne 0) {
    throw "cdk synth failed for app.py"
}

Write-Host "Deploying CDK app (all stacks)..." -ForegroundColor Green
cdk deploy --all --require-approval never @contextArgs --profile $env:AWS_PROFILE
if ($LASTEXITCODE -ne 0) {
    throw "cdk deploy failed for app.py"
}

Write-Host "Application deployment complete!" -ForegroundColor Green

