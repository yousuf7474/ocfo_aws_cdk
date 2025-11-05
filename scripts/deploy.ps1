param(
  [string]$Project = $env:PROJECT,
  [string]$Environment = $env:ENVIRONMENT,
  [string]$Region = $env:AWS_REGION,
  [string]$Account = $env:AWS_ACCOUNT_ID,
  [string]$AWS_PROFILE = $env:AWS_PROFILE,
  [string]$VpcId = $env:VpcId,
  [string]$DdbEndpoint = $env:DDB_ENDPOINT,
  [string]$S3Endpoint = $env:S3_ENDPOINT,
  [ValidateSet("PRIVATE_WITH_EGRESS","PRIVATE_ISOLATED","ISOLATED")]
  [string]$SubnetType = $env:SUBNET_TYPE,
  [string]$S3KmsKeyArn = $env:S3_KMS_KEY_ARN,
  [string]$DefaultKmsKeyArn = $env:DEFAULT_KMS_KEY_ARN,
  [string]$CodeStarConnectionArn = $env:CODESTAR_CONNECTION_ARN
)

$ErrorActionPreference = "Stop"

# Validate required environment variables (fail fast for missing config)
$requiredEnv = @(
  @{ Name = "PROJECT";                Value = $Project },
  @{ Name = "ENVIRONMENT";            Value = $Environment },
  @{ Name = "AWS_REGION";             Value = $Region },
  @{ Name = "AWS_ACCOUNT_ID";         Value = $Account },
  @{ Name = "AWS_PROFILE";            Value = $AWS_PROFILE },
  @{ Name = "CODESTAR_CONNECTION_ARN";Value = $CodeStarConnectionArn },
  @{ Name = "DEFAULT_KMS_KEY_ARN";    Value = $DefaultKmsKeyArn },
  @{ Name = "S3_KMS_KEY_ARN";         Value = $S3KmsKeyArn },
  @{ Name = "VpcId";                  Value = $VpcId }
)

$missing = @()
foreach ($item in $requiredEnv) {
  if ([string]::IsNullOrWhiteSpace($item.Value)) { $missing += $item.Name }
}
if ($missing.Count -gt 0) {
  Write-Error ("Missing required environment variables: {0}. Set them before running. " -f ($missing -join ", "))
  exit 1
}

# Validate ARN format for KMS keys and CodeStar Connection
if (-not $S3KmsKeyArn.StartsWith("arn:")) { Write-Error "S3_KMS_KEY_ARN must start with 'arn:'"; exit 1 }
if (-not $DefaultKmsKeyArn.StartsWith("arn:")) { Write-Error "DEFAULT_KMS_KEY_ARN must start with 'arn:'"; exit 1 }
if (-not $CodeStarConnectionArn.StartsWith("arn:")) { Write-Error "CODESTAR_CONNECTION_ARN must start with 'arn:'"; exit 1 }

if (-not (Test-Path .\.venv\Scripts\python.exe)) { python -m venv .venv }
& .\.venv\Scripts\Activate.ps1
pip install -U pip
pip install -r requirements.txt
Set-Location infra
pip install -r requirements.txt

$env:CDK_DEFAULT_ACCOUNT = $Account
$env:CDK_DEFAULT_REGION = $Region
if ($AWS_PROFILE -ne "") { $env:AWS_PROFILE = $AWS_PROFILE }
$env:CODESTAR_CONNECTION_ARN = $CodeStarConnectionArn

# Optional environment for new stacks
if ($VpcId -ne "") { $env:VPC_ID = $VpcId }
if ($DdbEndpoint -ne "") { $env:DDB_ENDPOINT = $DdbEndpoint }
if ($S3Endpoint -ne "") { $env:S3_ENDPOINT = $S3Endpoint }
if ($SubnetType -ne "") { $env:SUBNET_TYPE = $SubnetType }

# Set required KMS key ARNs (already validated above)
$env:S3_KMS_KEY_ARN = $S3KmsKeyArn
$env:DEFAULT_KMS_KEY_ARN = $DefaultKmsKeyArn

if ($AWS_PROFILE -ne "") {
  cdk bootstrap aws://$Account/$Region --profile $AWS_PROFILE
  cdk synth -c project=$Project -c environment=$Environment --profile $AWS_PROFILE
  cdk deploy --require-approval never -c project=$Project -c environment=$Environment --profile $AWS_PROFILE
} else {
  cdk bootstrap aws://$Account/$Region
  cdk synth -c project=$Project -c environment=$Environment
  cdk deploy --require-approval never -c project=$Project -c environment=$Environment
}


