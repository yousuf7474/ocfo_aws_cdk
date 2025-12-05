param(
  [string[]]$Projects = $null,
  [string]$Environment = $env:ENVIRONMENT,
  [string]$Region = $env:AWS_REGION,
  [string]$Account = $env:AWS_ACCOUNT_ID,
  [string]$AWS_PROFILE = $env:AWS_PROFILE,
  [string]$VpcId = $env:VpcId,
  [string]$DdbEndpoint = $env:DDB_ENDPOINT,
  [string]$S3Endpoint = $env:S3_ENDPOINT,
  [ValidateSet("PRIVATE_WITH_EGRESS","PRIVATE_ISOLATED","ISOLATED")]
  [string]$SubnetType,
  [string]$UseKms = $env:USE_KMS,
  [string]$S3KmsKeyArn = $env:S3_KMS_KEY_ARN,
  [string]$DefaultKmsKeyArn = $env:DEFAULT_KMS_KEY_ARN,
  [string]$CodeStarConnectionArn = $env:CODESTAR_CONNECTION_ARN
)

$ErrorActionPreference = "Stop"

# Load .env values (parent .env then scripts\.env)
function Load-DotEnv {
  param([string[]]$Paths)
  foreach ($p in $Paths) {
    try {
      if (-not (Test-Path $p)) { continue }
      Write-Host "Loading environment from: $p" -ForegroundColor DarkGray
      foreach ($line in Get-Content -Path $p -Encoding UTF8) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith("#")) { continue }
        if ($t.StartsWith("export ")) { $t = $t.Substring(7).Trim() }
        $eq = $t.IndexOf("=")
        if ($eq -lt 1) { continue }
        $name = $t.Substring(0, $eq).Trim()
        $value = $t.Substring($eq + 1).Trim()
        if (($value.StartsWith("'") -and $value.EndsWith("'")) -or ($value.StartsWith('"') -and $value.EndsWith('"'))) {
          $value = $value.Substring(1, $value.Length - 2)
        }
        $value = [System.Environment]::ExpandEnvironmentVariables($value)
        if ($name) { Set-Item -Path env:$name -Value $value -Force | Out-Null }
      }
    } catch {
      Write-Host "Warning: failed to load .env file at $p : $_" -ForegroundColor Yellow
    }
  }
}
$parentEnv = Join-Path $PSScriptRoot "..\.env"
$scriptsEnv = Join-Path $PSScriptRoot ".env"
Load-DotEnv -Paths @($parentEnv, $scriptsEnv)

# Backfill missing parameters from environment after .env load
if (-not $Projects -or $Projects.Count -eq 0) {
  $Projects = @("ofos.aws","oft.aws","ocio.aws")
}
$expandedProjects = @()
foreach ($entry in $Projects) {
  if (-not $entry) { continue }
  $expandedProjects += ($entry -split ",")
}
$Projects = $expandedProjects | ForEach-Object { $_.Trim() } | Where-Object { $_ }
if ($Projects.Count -eq 0) {
  Write-Error "No projects specified. Provide at least one project name."
  exit 1
}
if ([string]::IsNullOrWhiteSpace($Environment)) { $Environment = $env:ENVIRONMENT }
if ([string]::IsNullOrWhiteSpace($Region)) { $Region = $env:AWS_REGION }
if ([string]::IsNullOrWhiteSpace($Account)) { $Account = $env:AWS_ACCOUNT_ID }
if ([string]::IsNullOrWhiteSpace($AWS_PROFILE)) { $AWS_PROFILE = $env:AWS_PROFILE }
if ([string]::IsNullOrWhiteSpace($VpcId)) { $VpcId = $env:VpcId }
if ([string]::IsNullOrWhiteSpace($DdbEndpoint)) { $DdbEndpoint = $env:DDB_ENDPOINT }
if ([string]::IsNullOrWhiteSpace($S3Endpoint)) { $S3Endpoint = $env:S3_ENDPOINT }
if ([string]::IsNullOrWhiteSpace($SubnetType)) {
  $candidateSubnet = $env:SUBNET_TYPE
  $allowedSubnetTypes = @("PRIVATE_WITH_EGRESS","PRIVATE_ISOLATED","ISOLATED")
  if (-not [string]::IsNullOrWhiteSpace($candidateSubnet)) {
    $upper = $candidateSubnet.ToUpperInvariant()
    if ($allowedSubnetTypes -contains $upper) { $SubnetType = $upper }
  }
}
if ([string]::IsNullOrWhiteSpace($UseKms)) { $UseKms = $env:USE_KMS }
if ([string]::IsNullOrWhiteSpace($S3KmsKeyArn)) { $S3KmsKeyArn = $env:S3_KMS_KEY_ARN }
if ([string]::IsNullOrWhiteSpace($DefaultKmsKeyArn)) { $DefaultKmsKeyArn = $env:DEFAULT_KMS_KEY_ARN }
if ([string]::IsNullOrWhiteSpace($CodeStarConnectionArn)) { $CodeStarConnectionArn = $env:CODESTAR_CONNECTION_ARN }

# Normalize boolean string to $true/$false (default: $true to preserve current behavior)
function Convert-ToBool([string]$val, [bool]$default=$true) {
  if ([string]::IsNullOrWhiteSpace($val)) { return $default }
  $v = $val.Trim().ToLowerInvariant()
  if (@("1","true","yes","y","on") -contains $v) { return $true }
  if (@("0","false","no","n","off") -contains $v) { return $false }
  return $default
}
$UseKmsBool = Convert-ToBool $UseKms $true
$UseKmsNormalized = if ($UseKmsBool) { "true" } else { "false" }

# Validate required environment variables (fail fast for missing config)
$requiredEnv = @(
  @{ Name = "ENVIRONMENT";            Value = $Environment },
  @{ Name = "AWS_REGION";             Value = $Region },
  @{ Name = "AWS_ACCOUNT_ID";         Value = $Account },
  @{ Name = "AWS_PROFILE";            Value = $AWS_PROFILE },
  @{ Name = "CODESTAR_CONNECTION_ARN";Value = $CodeStarConnectionArn },
  @{ Name = "VpcId";                  Value = $VpcId }
)
# Add KMS key requirements only when using KMS
if ($UseKmsBool) {
  $requiredEnv += @(
    @{ Name = "DEFAULT_KMS_KEY_ARN";    Value = $DefaultKmsKeyArn },
    @{ Name = "S3_KMS_KEY_ARN";         Value = $S3KmsKeyArn }
  )
}

$missing = @()
foreach ($item in $requiredEnv) {
  if ([string]::IsNullOrWhiteSpace($item.Value)) { $missing += $item.Name }
}
if ($missing.Count -gt 0) {
  Write-Error ("Missing required environment variables: {0}. Set them before running. " -f ($missing -join ", "))
  exit 1
}

# Validate ARN format for KMS keys and CodeStar Connection
if (-not $CodeStarConnectionArn.StartsWith("arn:")) { Write-Error "CODESTAR_CONNECTION_ARN must start with 'arn:'"; exit 1 }
if ($UseKmsBool) {
  if (-not $S3KmsKeyArn.StartsWith("arn:")) { Write-Error "S3_KMS_KEY_ARN must start with 'arn:'"; exit 1 }
  if (-not $DefaultKmsKeyArn.StartsWith("arn:")) { Write-Error "DEFAULT_KMS_KEY_ARN must start with 'arn:'"; exit 1 }
}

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
$env:USE_KMS = $UseKmsNormalized
$env:ENVIRONMENT = $Environment

# Ensure any previous session override is cleared; jsii should use its packaged runtime
if (Test-Path Env:JSII_RUNTIME) { Remove-Item Env:JSII_RUNTIME -ErrorAction SilentlyContinue }

# Optional environment for new stacks
if ($VpcId -ne "") { $env:VPC_ID = $VpcId }
if ($DdbEndpoint -ne "") { $env:DDB_ENDPOINT = $DdbEndpoint }
if ($S3Endpoint -ne "") { $env:S3_ENDPOINT = $S3Endpoint }
if ($SubnetType -ne "") { $env:SUBNET_TYPE = $SubnetType }

# Set required KMS key ARNs (already validated above)
if ($UseKmsBool) {
  $env:S3_KMS_KEY_ARN = $S3KmsKeyArn
  $env:DEFAULT_KMS_KEY_ARN = $DefaultKmsKeyArn
} else {
  if (Test-Path Env:S3_KMS_KEY_ARN) { Remove-Item Env:S3_KMS_KEY_ARN -ErrorAction SilentlyContinue }
  if (Test-Path Env:DEFAULT_KMS_KEY_ARN) { Remove-Item Env:DEFAULT_KMS_KEY_ARN -ErrorAction SilentlyContinue }
}
$env:AWS_REGION = $Region
$env:AWS_DEFAULT_REGION = $Region
$env:AWS_SDK_LOAD_CONFIG = '1'
$projectsContext = ($Projects -join ",")
$env:PROJECTS = $projectsContext

function Invoke-AwsCli {
  param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Args)
  $awsExe = (Get-Command aws.exe -ErrorAction SilentlyContinue).Source
  if (-not $awsExe) { $awsExe = "aws" }
  $finalArgs = @()
  $finalArgs += $Args
  # Add --profile only if a non-empty value exists
  $hasProfile = $false
  for ($i = 0; $i -lt $finalArgs.Count; $i++) {
    if ($finalArgs[$i] -eq "--profile") { $hasProfile = $true; break }
  }
  $profileValue = $AWS_PROFILE
  if ([string]::IsNullOrWhiteSpace($profileValue)) { $profileValue = $env:AWS_PROFILE }
  if (-not $hasProfile -and -not [string]::IsNullOrWhiteSpace($profileValue)) {
    $profileValue = $profileValue.Trim()
    if ($profileValue -and -not ($profileValue.StartsWith("-"))) {
      $finalArgs += @("--profile", $profileValue)
    }
  }
  $oldEap = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  try {
    $out = & $awsExe @finalArgs 2>&1
    $code = $LASTEXITCODE
  } catch {
    $out = $_ | Out-String
    $code = 1
  } finally {
    $ErrorActionPreference = $oldEap
  }
  Set-Variable -Name LASTEXITCODE -Value $code -Scope Global
  return $out
}

# Check if environment is already bootstrapped (assets bucket or CDKToolkit stack)
$bucketQualifier = if ([string]::IsNullOrWhiteSpace($env:CDK_QUALIFIER)) { "hnb659fds" } else { $env:CDK_QUALIFIER.Trim() }
$assetsBucket = "cdk-$bucketQualifier-assets-$Account-$Region"
$isBootstrapped = $false

# Enforce that the active AWS CLI identity matches the configured Account to avoid cross-account bucket checks
try {
  $idJson = Invoke-AwsCli sts get-caller-identity
  if ($LASTEXITCODE -eq 0 -and $idJson) {
    $idObj = $idJson | ConvertFrom-Json
    if ($idObj -and $idObj.Account) {
      if ($idObj.Account -ne $Account) {
        Write-Host ("Configured AWS_ACCOUNT_ID ({0}) does not match active AWS CLI account ({1}) for profile '{2}'. " -f $Account, $idObj.Account, ($env:AWS_PROFILE)) -ForegroundColor Yellow
        Write-Error "Account mismatch detected. Switch AWS_PROFILE or set AWS_ACCOUNT_ID to the active account before deploying."
        exit 1
      }
    }
  }
} catch { }

Invoke-AwsCli s3api head-bucket --bucket $assetsBucket 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  $isBootstrapped = $true
  Write-Host "Bootstrap detected (bucket exists): $assetsBucket" -ForegroundColor DarkGray
} else {
  $stackJson = Invoke-AwsCli cloudformation describe-stacks --stack-name CDKToolkit --region $Region 2>$null
  if ($LASTEXITCODE -eq 0 -and $stackJson) {
    try {
      $stackObj = $stackJson | ConvertFrom-Json
      if ($stackObj.Stacks.Count -gt 0 -and $stackObj.Stacks[0].StackStatus -like "*COMPLETE*") {
        $isBootstrapped = $true
        Write-Host "Bootstrap detected (CDKToolkit stack present)." -ForegroundColor DarkGray
      }
    } catch { }
  }
}

if (-not $isBootstrapped) {
  Write-Host "Bootstrapping environment (account=$Account region=$Region)..." -ForegroundColor Cyan
  & (Join-Path $PSScriptRoot "bootstrap.ps1") -Account $Account -Region $Region
} else {
  Write-Host "Environment already bootstrapped; skipping bootstrap." -ForegroundColor Green
}

# Pre-deployment check: Verify no Connect instance exists with the same alias
Write-Host "Checking for existing Connect instances..." -ForegroundColor Cyan
$instancesJson = $null
$instanceSummaries = @()
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  $instancesJson = Invoke-AwsCli connect list-instances --region $Region --output json 2>&1
  $ErrorActionPreference = $oldErrorAction
  if ($LASTEXITCODE -eq 0 -and $instancesJson) {
    $instancesObj = $instancesJson | ConvertFrom-Json
    if ($instancesObj -and $instancesObj.InstanceSummaryList) {
      $instanceSummaries = $instancesObj.InstanceSummaryList
    }
  }
} catch {
  Write-Host "  Warning: Could not check for existing Connect instances: $_" -ForegroundColor Yellow
}

foreach ($proj in $Projects) {
  $instanceAlias = "$proj-$Environment"
  $existingInstance = $null
  foreach ($instance in $instanceSummaries) {
    if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
      $existingInstance = $instance
      break
    }
  }

  if ($existingInstance) {
    Write-Host "  [WARNING] Found existing Connect instance with alias '$instanceAlias':" -ForegroundColor Yellow
    Write-Host "    Instance ID: $($existingInstance.Id)" -ForegroundColor Yellow
    Write-Host "    Status: $($existingInstance.InstanceStatus)" -ForegroundColor Yellow
    Write-Host "    ARN: $($existingInstance.Arn)" -ForegroundColor Gray
    Write-Host ""
    Write-Host "  This may cause deployment to fail if the instance is not managed by this CDK stack." -ForegroundColor Yellow
    Write-Host "  If you just ran destroy.ps1, wait a few minutes for instance deletion to complete." -ForegroundColor Yellow
    Write-Host "  Or manually delete the instance with:" -ForegroundColor Yellow
    $__profilePart = if ([string]::IsNullOrWhiteSpace($AWS_PROFILE)) { "" } else { " --profile $AWS_PROFILE" }
    Write-Host "    aws connect delete-instance --instance-id $($existingInstance.Id) --region $Region$__profilePart" -ForegroundColor Gray
    Write-Host ""
    $continue = Read-Host "Continue with deployment anyway? (yes/no)"
    if ($continue -ne "yes") {
      Write-Host "Deployment cancelled." -ForegroundColor Yellow
      exit 0
    }
  } else {
    Write-Host "  [OK] No existing Connect instance found with alias: $instanceAlias" -ForegroundColor Green
  }
}

Write-Host ""

# Use environment-driven profile; do not pass --profile on the CLI
Write-Host "Synthesizing CDK stack..." -ForegroundColor Cyan
cdk synth -c projects="$projectsContext" -c environment=$Environment -c use_kms=$UseKmsNormalized
if ($LASTEXITCODE -ne 0) {
  Write-Error "CDK synthesis failed. Check the errors above."
  exit 1
}

Write-Host "Deploying CDK stack..." -ForegroundColor Cyan
cdk deploy --all --require-approval never -c projects="$projectsContext" -c environment=$Environment -c use_kms=$UseKmsNormalized
if ($LASTEXITCODE -ne 0) {
  Write-Error "CDK deployment failed. Check the errors above."
  exit 1
}

Write-Host ""
Write-Host "===========================================" -ForegroundColor Green
Write-Host "Deployment completed successfully!" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Green
Write-Host ""


