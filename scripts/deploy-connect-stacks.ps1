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
Set-EnvDefault -Name "ENVIRONMENT" -DefaultValue "dev"
Set-EnvDefault -Name "USE_KMS" -DefaultValue "true"
Set-EnvDefault -Name "RETAIN_CONNECT_INSTANCE" -DefaultValue "true"
Set-EnvDefault -Name "DEPLOY_PIPELINES" -DefaultValue "false"  # Set to "true" to deploy CodePipelines instead of direct core stacks
Set-EnvDefault -Name "AWS_PROFILE" -DefaultValue "ocfo_dev"
# Optional networking overrides for LambdaStack (leave blank if not needed)
Set-EnvDefault -Name "VPC_ID" -DefaultValue "vpc-0c61a173fa86ac820"
Set-EnvDefault -Name "SUBNET_TYPE" -DefaultValue ""
Set-EnvDefault -Name "DDB_ENDPOINT" -DefaultValue ""
Set-EnvDefault -Name "S3_ENDPOINT" -DefaultValue ""
# Set AWS account and region
Set-EnvDefault -Name "AWS_ACCOUNT_ID" -DefaultValue "538393771272"
Set-EnvDefault -Name "AWS_REGION" -DefaultValue "us-east-1"
Set-EnvDefault -Name "CDK_DEFAULT_ACCOUNT" -DefaultValue $env:AWS_ACCOUNT_ID
Set-EnvDefault -Name "CDK_DEFAULT_REGION" -DefaultValue $env:AWS_REGION

# Pipeline deployments require repository metadata
# (Ignored when DEPLOY_PIPELINES=false but kept here so `cdk synth` always has them.)
Set-EnvDefault -Name "CODESTAR_CONNECTION_ARN" -DefaultValue "arn:aws:codeconnections:us-east-1:538393771272:connection/e647389d-8150-4330-8ac1-bffb81753db8"
Set-EnvDefault -Name "REPOSITORY_FULL_NAME" -DefaultValue "OCFO/Ocio_Aws_Connect"
Set-EnvDefault -Name "REPOSITORY_BRANCH" -DefaultValue "dev"

# Set KMS keys for OTR instance
Set-EnvDefault -Name "OTR_AWS_DEV_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/fa7afd2f-2e22-41db-8946-6dd64dc635d5"
Set-EnvDefault -Name "OTR_AWS_DEV_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/a92a8c91-845a-4eae-ab83-1dfed6358fd5"

# Set KMS keys for OFOS instance
Set-EnvDefault -Name "OFOS_AWS_DEV_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/8360a45e-ea01-4c3b-9ff7-dd2601768595"
Set-EnvDefault -Name "OFOS_AWS_DEV_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/99966249-1c87-4589-899f-92d88fb1fec3"

# Set KMS keys for OFT instance
Set-EnvDefault -Name "OFT_AWS_DEV_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/9a8bab64-759c-4213-b78f-4ce04a5c0298"
Set-EnvDefault -Name "OFT_AWS_DEV_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/a5614e9d-4bd4-4b8a-ae99-3797924167cb"

# Set KMS keys for OCIO instance
Set-EnvDefault -Name "OCIO_AWS_DEV_S3_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/6ed8b0f4-1b92-43b4-bb02-beb753a3e233"
Set-EnvDefault -Name "OCIO_AWS_DEV_DEFAULT_KMS_KEY_ARN" -DefaultValue "arn:aws:kms:us-east-1:061051261798:key/9bdf4c9f-f87a-4f9f-a762-6d8871642711"

# Existing Amazon Connect instances (required: CoreStack no longer creates instances)
Set-EnvDefault -Name "OFOS_AWS_DEV_CONNECT_INSTANCE_ID" -DefaultValue "f0759288-b9bd-4664-a802-af2a2ad5e3de"
Set-EnvDefault -Name "OFOS_AWS_DEV_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:538393771272:instance/f0759288-b9bd-4664-a802-af2a2ad5e3de"

Set-EnvDefault -Name "OTR_AWS_DEV_CONNECT_INSTANCE_ID" -DefaultValue "56c4910c-3f80-444b-a6bf-3bb02133ea7e"
Set-EnvDefault -Name "OTR_AWS_DEV_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:538393771272:instance/56c4910c-3f80-444b-a6bf-3bb02133ea7e"

Set-EnvDefault -Name "OCIO_AWS_DEV_CONNECT_INSTANCE_ID" -DefaultValue "3fbb9cd0-3af2-4ae9-8fd0-c0e935ae9177"
Set-EnvDefault -Name "OCIO_AWS_DEV_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:538393771272:instance/3fbb9cd0-3af2-4ae9-8fd0-c0e935ae9177"

Set-EnvDefault -Name "OFT_AWS_DEV_CONNECT_INSTANCE_ID" -DefaultValue "167292a1-13d9-4e57-8bb1-a36862ac89bf"
Set-EnvDefault -Name "OFT_AWS_DEV_CONNECT_INSTANCE_ARN" -DefaultValue "arn:aws:connect:us-east-1:538393771272:instance/167292a1-13d9-4e57-8bb1-a36862ac89bf"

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

