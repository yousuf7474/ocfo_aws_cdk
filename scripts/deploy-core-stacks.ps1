Param(
    [Parameter(Mandatory = $true)]
    [string]$Environment,
    [Parameter(Mandatory = $true)]
    [string]$AwsAccountId,
    [Parameter(Mandatory = $true)]
    [string]$AwsRegion,
    # KMS ARNs per project (required when -UseKms is true)
    [string]$OtrAwsS3KmsArn,
    [string]$OtrAwsDefaultKmsArn,
    [string]$OfosAwsS3KmsArn,
    [string]$OfosAwsDefaultKmsArn,
    [string]$OftAwsS3KmsArn,
    [string]$OftAwsDefaultKmsArn,
    [string]$OcioAwsS3KmsArn,
    [string]$OcioAwsDefaultKmsArn,
    [bool]$UseKms = $true,
    [bool]$RetainConnectInstance = $true,
    [bool]$DeployPipelines = $true,
    [string]$CodeStarConnectionArn = "arn:aws:codeconnections:us-east-2:396913714046:connection/d77dddf5-302b-44b6-a8e5-e587e8ddb195",
    [string]$RepositoryFullName = "OCFO/Ocio_Aws_Connect",
    [string]$RepositoryBranch = "prod-connect",
    [string]$AwsProfile = "ocfo_prod"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path | Split-Path -Parent
Set-Location $repoRoot

function Set-Env {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Value
    )
    Set-Item -Path "Env:$Name" -Value $Value
}

function Require-Value {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Value
    )
    if (-not $Value) {
        throw "Missing required value for $Name when UseKms is true."
    }
    return $Value
}

# Core app settings
Set-Env -Name "ENVIRONMENT" -Value $Environment
Set-Env -Name "AWS_ACCOUNT_ID" -Value $AwsAccountId
Set-Env -Name "AWS_REGION" -Value $AwsRegion
Set-Env -Name "USE_KMS" -Value ($UseKms.ToString().ToLower())
Set-Env -Name "RETAIN_CONNECT_INSTANCE" -Value ($RetainConnectInstance.ToString().ToLower())
Set-Env -Name "DEPLOY_PIPELINES" -Value ($DeployPipelines.ToString().ToLower())

# Per-instance KMS ARNs (required when UseKms is true).
if ($UseKms) {
    $map = @(
        @{ Project = "otr-aws";  S3 = $OtrAwsS3KmsArn;  Default = $OtrAwsDefaultKmsArn },
        @{ Project = "ofos-aws"; S3 = $OfosAwsS3KmsArn; Default = $OfosAwsDefaultKmsArn },
        @{ Project = "oft-aws";  S3 = $OftAwsS3KmsArn;  Default = $OftAwsDefaultKmsArn },
        @{ Project = "ocio-aws"; S3 = $OcioAwsS3KmsArn; Default = $OcioAwsDefaultKmsArn }
    )

    foreach ($entry in $map) {
        $alias = "$($entry.Project)-$Environment"
        $prefix = $alias.Replace("-", "_").ToUpper()
        $s3Var = "${prefix}_S3_KMS_KEY_ARN"
        $defaultVar = "${prefix}_DEFAULT_KMS_KEY_ARN"

        Set-Env -Name $s3Var -Value (Require-Value -Name $s3Var -Value $entry.S3)
        Set-Env -Name $defaultVar -Value (Require-Value -Name $defaultVar -Value $entry.Default)
    }
} else {
    $projects = @("otr-aws", "ofos-aws", "oft-aws", "ocio-aws")
    foreach ($project in $projects) {
        $alias = "$project-$Environment"
        $prefix = $alias.Replace("-", "_").ToUpper()
        $s3Var = "${prefix}_S3_KMS_KEY_ARN"
        $defaultVar = "${prefix}_DEFAULT_KMS_KEY_ARN"
        Remove-Item -Path "Env:$s3Var" -ErrorAction SilentlyContinue
        Remove-Item -Path "Env:$defaultVar" -ErrorAction SilentlyContinue
    }
}

# Optional: set an AWS profile for CLI/CDK
if ($AwsProfile) {
    Set-Env -Name "AWS_PROFILE" -Value $AwsProfile
}

# Pipeline metadata (required when deploying pipelines)
if ($DeployPipelines) {
    Set-Env -Name "CODESTAR_CONNECTION_ARN" -Value (Require-Value -Name "CODESTAR_CONNECTION_ARN" -Value $CodeStarConnectionArn)
    Set-Env -Name "REPOSITORY_FULL_NAME" -Value (Require-Value -Name "REPOSITORY_FULL_NAME" -Value $RepositoryFullName)
    Set-Env -Name "REPOSITORY_BRANCH" -Value (Require-Value -Name "REPOSITORY_BRANCH" -Value $RepositoryBranch)
} else {
    Remove-Item -Path "Env:CODESTAR_CONNECTION_ARN" -ErrorAction SilentlyContinue
    Remove-Item -Path "Env:REPOSITORY_FULL_NAME" -ErrorAction SilentlyContinue
    Remove-Item -Path "Env:REPOSITORY_BRANCH" -ErrorAction SilentlyContinue
}

Write-Host "Environment configured. Running cdk synth/deploy for core stacks..." -ForegroundColor Cyan

pushd "$repoRoot\infra"
try {
    Write-Host "Bootstrapping CDK environment (account/region)..." -ForegroundColor Green
    if ($AwsProfile) {
        cdk bootstrap aws://$AwsAccountId/$AwsRegion --profile $AwsProfile
    } else {
        cdk bootstrap aws://$AwsAccountId/$AwsRegion
    }

    $contextArgs = @(
        "-c", "environment=$Environment",
        "-c", "use_kms=$($UseKms.ToString().ToLower())",
        "-c", "retain_connect_instance=$($RetainConnectInstance.ToString().ToLower())",
        "-c", "deploy_pipelines=$($DeployPipelines.ToString().ToLower())"
    )

    if ($AwsProfile) {
        cdk synth @contextArgs --profile $AwsProfile
        cdk deploy --all --require-approval never @contextArgs --profile $AwsProfile
    } else {
        cdk synth @contextArgs
        cdk deploy --all --require-approval never @contextArgs
    }
} finally {
    popd
}

Write-Host "Done." -ForegroundColor Green

