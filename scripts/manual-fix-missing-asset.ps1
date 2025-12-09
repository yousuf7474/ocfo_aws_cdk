# PowerShell script to manually fix the missing AWS CLI layer asset
# This uploads the correct asset to S3 with the name CloudFormation expects

param(
    [string]$Profile = "ocfo_test",
    [string]$Region = "us-east-1",
    [string]$AccountId = "647132523552"
)

$ErrorActionPreference = "Stop"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Manual Fix: Upload Missing AWS CLI Layer" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# The asset CloudFormation is looking for (OLD hash - doesn't exist)
$missingAssetName = "d3adb8f8245549682ed42bc738adfed018ab3d9442ade840a7f42553830499d4.zip"

# The correct asset that exists in cdk.out (NEW hash)
$correctAssetName = "c49d356cac773d491c5f7ac148995a1181498a8e289429f8612a7f7e3814f535.zip"

# S3 bucket
$bucketName = "cdk-hnb659fds-assets-$AccountId-$Region"

# Navigate to infra directory
$repoRoot = Split-Path -Parent $PSScriptRoot
$infraDir = Join-Path $repoRoot "infra"
Set-Location -Path $infraDir

Write-Host "Step 1: Checking for correct asset in cdk.out..." -ForegroundColor Yellow
$localAssetPath = Join-Path "cdk.out" "asset.$correctAssetName"

if (-not (Test-Path $localAssetPath)) {
    Write-Host "  Asset not found locally. Running cdk synth first..." -ForegroundColor Magenta
    
    # Set required environment variables
    $env:ENVIRONMENT = "test"
    $env:USE_KMS = "true"
    $env:RETAIN_CONNECT_INSTANCE = "true"
    $env:DEPLOY_PIPELINES = "true"
    $env:AWS_ACCOUNT_ID = $AccountId
    $env:AWS_REGION = $Region
    $env:CDK_DEFAULT_ACCOUNT = $AccountId
    $env:CDK_DEFAULT_REGION = $Region
    $env:CODESTAR_CONNECTION_ARN = "arn:aws:codeconnections:us-east-1:647132523552:connection/6e97110f-d140-41fa-b8d5-71789cdb95fc"
    $env:REPOSITORY_FULL_NAME = "OCFO/Ocio_Aws_Connect"
    $env:REPOSITORY_BRANCH = "test"
    $env:VPC_ID = "vpc-0b23348fb44d73f9e"
    $env:OTR_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/de49148d-bd92-4340-9ddd-864f40c9eb29"
    $env:OTR_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/0465b6a9-86ca-4720-958f-b0940c825521"
    $env:OFOS_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/adeec607-34a4-466e-a799-5b915b8b8345"
    $env:OFOS_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/9e6ce2d8-0460-407d-b076-cf9f40cba74a"
    $env:OFT_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/8d06f4d3-fc10-45df-9e64-961059f44eae"
    $env:OFT_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/6a187304-bad7-4d9a-9b24-75e6f9d5618f"
    $env:OCIO_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/cdf2375d-caea-4571-af1c-623ce31c62c1"
    $env:OCIO_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:061051261798:key/f2a5f8d3-9cdd-4db2-8ec5-b693b419d854"
    
    cdk synth -c environment=test -c use_kms=true -c retain_connect_instance=true -c deploy_pipelines=true --profile $Profile
    
    if (-not (Test-Path $localAssetPath)) {
        Write-Host "  ERROR: Asset still not found after synth!" -ForegroundColor Red
        exit 1
    }
}

Write-Host "  Found: $localAssetPath" -ForegroundColor Green

Write-Host ""
Write-Host "Step 2: Uploading asset to S3 with MISSING name..." -ForegroundColor Yellow
Write-Host "  Source: $localAssetPath" -ForegroundColor Gray
Write-Host "  Destination: s3://$bucketName/$missingAssetName" -ForegroundColor Gray

aws s3 cp $localAssetPath "s3://$bucketName/$missingAssetName" --profile $Profile

if ($LASTEXITCODE -eq 0) {
    Write-Host "  ✓ Asset uploaded successfully!" -ForegroundColor Green
} else {
    Write-Host "  ✗ Upload failed!" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Step 3: Also uploading with CORRECT name for future deployments..." -ForegroundColor Yellow
aws s3 cp $localAssetPath "s3://$bucketName/$correctAssetName" --profile $Profile

if ($LASTEXITCODE -eq 0) {
    Write-Host "  ✓ Asset uploaded successfully!" -ForegroundColor Green
} else {
    Write-Host "  ✗ Upload failed (non-critical)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Step 4: Verifying uploads..." -ForegroundColor Yellow
$checkMissing = aws s3 ls "s3://$bucketName/$missingAssetName" --profile $Profile 2>$null
$checkCorrect = aws s3 ls "s3://$bucketName/$correctAssetName" --profile $Profile 2>$null

if ($checkMissing) {
    Write-Host "  ✓ $missingAssetName exists in S3" -ForegroundColor Green
} else {
    Write-Host "  ✗ $missingAssetName NOT found!" -ForegroundColor Red
}

if ($checkCorrect) {
    Write-Host "  ✓ $correctAssetName exists in S3" -ForegroundColor Green
} else {
    Write-Host "  ✗ $correctAssetName NOT found!" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Manual Fix Complete!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "The missing asset has been uploaded to S3." -ForegroundColor White
Write-Host "Now you can:" -ForegroundColor Yellow
Write-Host "  1. Retry the failed pipeline in AWS CodePipeline console" -ForegroundColor White
Write-Host "  2. Or delete the failed stacks and redeploy" -ForegroundColor White
Write-Host ""
Write-Host "To retry pipelines, go to:" -ForegroundColor Gray
Write-Host "  https://console.aws.amazon.com/codesuite/codepipeline/pipelines?region=$Region" -ForegroundColor White

