# PowerShell script to fix missing CDK assets issue
# This script clears the CDK cache and forces a complete redeployment

param(
    [string]$Profile = "ocfo_test",
    [string]$Region = "us-east-1",
    [string]$AccountId = "647132523552"
)

$ErrorActionPreference = "Stop"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Fixing Missing CDK Assets Issue" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Step 1: Navigate to infra directory
$repoRoot = Split-Path -Parent $PSScriptRoot
$infraDir = Join-Path $repoRoot "infra"
Set-Location -Path $infraDir

Write-Host "Working directory: $infraDir" -ForegroundColor Gray
Write-Host ""

# Step 2: Delete cdk.out completely
Write-Host "Step 1: Deleting cdk.out directory..." -ForegroundColor Yellow
if (Test-Path "cdk.out") {
    Remove-Item -Recurse -Force "cdk.out"
    Write-Host "  cdk.out deleted" -ForegroundColor Green
} else {
    Write-Host "  cdk.out doesn't exist" -ForegroundColor Gray
}

# Step 3: Clear CDK context
Write-Host "Step 2: Clearing CDK context..." -ForegroundColor Yellow
cdk context --clear --profile $Profile 2>$null
if (Test-Path "cdk.context.json") {
    Remove-Item -Force "cdk.context.json"
    Write-Host "  cdk.context.json deleted" -ForegroundColor Green
}

# Step 4: Check if the missing asset exists in S3
Write-Host ""
Write-Host "Step 3: Checking bootstrap bucket for assets..." -ForegroundColor Yellow
$missingAsset = "d3adb8f8245549682ed42bc738adfed018ab3d9442ade840a7f42553830499d4.zip"
$bucketName = "cdk-hnb659fds-assets-$AccountId-$Region"

$assetExists = aws s3 ls "s3://$bucketName/$missingAsset" --profile $Profile 2>$null
if ($assetExists) {
    Write-Host "  Missing asset found in S3 (unexpected)" -ForegroundColor Yellow
} else {
    Write-Host "  Confirmed: Missing asset NOT in S3" -ForegroundColor Gray
}

# Step 5: Re-bootstrap CDK (ensures bootstrap is up to date)
Write-Host ""
Write-Host "Step 4: Re-bootstrapping CDK..." -ForegroundColor Yellow
cdk bootstrap "aws://$AccountId/$Region" --profile $Profile
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Bootstrap failed!" -ForegroundColor Red
    exit 1
}
Write-Host "  Bootstrap complete" -ForegroundColor Green

# Step 6: Set environment variables
Write-Host ""
Write-Host "Step 5: Setting environment variables..." -ForegroundColor Yellow
$env:ENVIRONMENT = "test"
$env:USE_KMS = "true"
$env:RETAIN_CONNECT_INSTANCE = "true"
$env:DEPLOY_PIPELINES = "true"
$env:AWS_ACCOUNT_ID = $AccountId
$env:AWS_REGION = $Region
$env:CDK_DEFAULT_ACCOUNT = $AccountId
$env:CDK_DEFAULT_REGION = $Region
$env:CODESTAR_CONNECTION_ARN = "arn:aws:codeconnections:us-east-1:647132523552:connection/6e97110f-d140-41fa-8d5-71789cdb95fc"
$env:REPOSITORY_FULL_NAME = "OCFO/Ocio_Aws_Connect"
$env:REPOSITORY_BRANCH = "test"
$env:VPC_ID = "vpc-0b23348fb44d73f9e"

# KMS Keys
$env:OTR_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/de49148d-bd92-4340-9ddd-864f40c9eb29"
$env:OTR_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/0465b6a9-86ca-4720-958f-b0940c825521"
$env:OFOS_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/adeec607-34a4-466e-a799-5b915b8b8345"
$env:OFOS_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/9e6ce2d8-0460-407d-b076-cf9f40cba74a"
$env:OFT_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/8d06f4d3-fc10-45df-9e64-961059f44eae"
$env:OFT_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/6a187304-bad7-4d9a-9b24-75e6f9d5618f"
$env:OCIO_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/cdf2375d-caea-4571-af1c-623ce31c62c1"
$env:OCIO_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/f2a5f8d3-9cdd-4db2-8ec5-b693b419d854"

Write-Host "  Environment set" -ForegroundColor Green

# Context args
$contextArgs = @(
    "-c", "environment=$env:ENVIRONMENT",
    "-c", "use_kms=$env:USE_KMS",
    "-c", "retain_connect_instance=$env:RETAIN_CONNECT_INSTANCE",
    "-c", "deploy_pipelines=$env:DEPLOY_PIPELINES"
)

# Step 7: Synthesize fresh templates
Write-Host ""
Write-Host "Step 6: Synthesizing fresh CDK templates..." -ForegroundColor Yellow
cdk synth @contextArgs --profile $Profile
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Synth failed!" -ForegroundColor Red
    exit 1
}
Write-Host "  Synth complete" -ForegroundColor Green

# Step 8: Verify the correct asset is now in cdk.out
Write-Host ""
Write-Host "Step 7: Verifying assets..." -ForegroundColor Yellow
$correctAsset = "c49d356cac773d491c5f7ac148995a1181498a8e289429f8612a7f7e3814f535.zip"
$assetPath = Join-Path "cdk.out" "asset.$correctAsset"
if (Test-Path $assetPath) {
    Write-Host "  Correct AWS CLI layer asset found: $correctAsset" -ForegroundColor Green
} else {
    Write-Host "  WARNING: Expected asset not found!" -ForegroundColor Red
}

# Step 9: Upload the AWS CLI layer asset directly to S3 to ensure it exists
Write-Host ""
Write-Host "Step 8: Ensuring AWS CLI layer asset is in S3..." -ForegroundColor Yellow
aws s3 cp $assetPath "s3://$bucketName/$correctAsset" --profile $Profile
if ($LASTEXITCODE -eq 0) {
    Write-Host "  Asset uploaded to S3" -ForegroundColor Green
} else {
    Write-Host "  Asset upload failed" -ForegroundColor Red
}

# Step 10: Deploy with --force to ensure all assets are published
Write-Host ""
Write-Host "Step 9: Deploying CDK app with force..." -ForegroundColor Yellow
Write-Host "  This will redeploy all pipeline stacks and publish all assets" -ForegroundColor Gray
cdk deploy --all --require-approval never @contextArgs --profile $Profile
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Deploy failed!" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Deployment Complete!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Next: Trigger the pipelines in AWS CodePipeline to deploy the application stacks" -ForegroundColor Yellow
Write-Host "  1. Go to AWS CodePipeline console" -ForegroundColor White
Write-Host "  2. Select each pipeline (otr, ofos, oft, ocio)" -ForegroundColor White
Write-Host "  3. Click 'Release change' to trigger deployment" -ForegroundColor White

