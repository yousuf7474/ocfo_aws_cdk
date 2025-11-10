param(
  [string]$Region = $env:AWS_REGION,
  [string]$Account = $env:AWS_ACCOUNT_ID,
  [string]$AWS_PROFILE = $env:AWS_PROFILE,
  [string]$Qualifier = $env:CDK_QUALIFIER,
  [string]$ToolkitStackName = $env:CDK_TOOLKIT_STACK_NAME
)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$venvPath = Join-Path $repoRoot ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"
$infraDir = Join-Path $repoRoot "infra"

# Create venv only if it doesn't exist
if (-not (Test-Path $venvPython)) {
  python -m venv $venvPath
}

# Activate venv if not already active or not this one
if (-not $env:VIRTUAL_ENV -or ($env:VIRTUAL_ENV -ne $venvPath)) {
  & (Join-Path $venvPath "Scripts\Activate.ps1")
}

# Use python -m pip to avoid Windows file lock issues
python -m pip install --upgrade pip
python -m pip install -r (Join-Path $repoRoot "requirements.txt")
Push-Location $infraDir
python -m pip install -r requirements.txt

$env:CDK_DEFAULT_ACCOUNT = $Account
$env:CDK_DEFAULT_REGION = $Region
if ($AWS_PROFILE -ne "") { $env:AWS_PROFILE = $AWS_PROFILE }
$env:AWS_REGION = $Region
$env:AWS_DEFAULT_REGION = $Region
$env:AWS_SDK_LOAD_CONFIG = '1'

function Invoke-AwsCli {
  param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Args)
  $awsExe = (Get-Command aws.exe -ErrorAction SilentlyContinue).Source
  if (-not $awsExe) { $awsExe = "aws" }
  $finalArgs = @()
  $finalArgs += $Args
  # Inject profile only when provided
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

if ([string]::IsNullOrWhiteSpace($Region)) {
  Write-Error "AWS Region is required. Set -Region or AWS_REGION."
  exit 1
}
if ([string]::IsNullOrWhiteSpace($Account)) {
  Write-Error "AWS Account is required. Set -Account or AWS_ACCOUNT_ID."
  exit 1
}
if ([string]::IsNullOrWhiteSpace($ToolkitStackName)) {
  $ToolkitStackName = "CDKToolkit"
}

# Verify the active CLI identity matches the target account (fail fast if missing)
$profileInUse = if (-not [string]::IsNullOrWhiteSpace($AWS_PROFILE)) { $AWS_PROFILE } else { $env:AWS_PROFILE }
try {
  $rawId = Invoke-AwsCli sts get-caller-identity
  $identity = $rawId | ConvertFrom-Json
  if (-not $identity -or -not $identity.Account) {
    throw "No identity"
  }
  if ($identity.Account -ne $Account) {
    Write-Error ("Active AWS CLI account {0} does not match target Account {1}. Set your credentials/profile or pass the correct -Account." -f $identity.Account, $Account)
    Pop-Location; exit 1
  }
} catch {
  Write-Error ("No valid AWS credentials found. Run: aws sso login --profile {0}" -f $profileInUse)
  Pop-Location; exit 1
}

# Idempotent bootstrap: skip if bucket/stack already exists
$bucketQualifier = if ([string]::IsNullOrWhiteSpace($Qualifier)) { "hnb659fds" } else { $Qualifier.Trim() }
$bucketName = ("cdk-{0}-assets-{1}-{2}" -f $bucketQualifier, $Account, $Region)
$isBootstrapped = $false
Invoke-AwsCli s3api head-bucket --bucket $bucketName 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  $isBootstrapped = $true
  Write-Host "Bootstrap assets bucket already exists: $bucketName"
} else {
  # Check CFN stack as a fallback
  $stackJson = Invoke-AwsCli cloudformation describe-stacks --stack-name $ToolkitStackName --region $Region 2>$null
  if ($LASTEXITCODE -eq 0 -and $stackJson) {
    try {
      $stack = $stackJson | ConvertFrom-Json
      if ($stack.Stacks.Count -gt 0 -and $stack.Stacks[0].StackStatus -like "*COMPLETE*") {
        # Try to discover the actual bucket name from outputs and verify it exists
        $outputs = $stack.Stacks[0].Outputs
        if ($outputs) {
          $bucketOutput = $outputs | Where-Object { $_.OutputKey -match "Bucket" -and $_.OutputValue -match "^[a-z0-9.-]+$" } | Select-Object -First 1
          if ($bucketOutput -and $bucketOutput.OutputValue) {
            Invoke-AwsCli s3api head-bucket --bucket $bucketOutput.OutputValue 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
              $isBootstrapped = $true
              $bucketName = $bucketOutput.OutputValue
              Write-Host "Detected bootstrap bucket from CDKToolkit outputs: $bucketName"
            }
          }
        }
        if (-not $isBootstrapped) {
          Write-Host "CDKToolkit exists but assets bucket not verified; will (re)bootstrap."
        }
      }
    } catch {
      # ignore parse issues
    }
  }
}

if (-not $isBootstrapped) {
  Write-Host "Bootstrapping account $Account in $Region..."
  # Keep bootstrap minimal to avoid argument parsing edge cases; rely on defaults
  $bootstrapArgs = @("bootstrap","aws://$Account/$Region")
  if (-not [string]::IsNullOrWhiteSpace($AWS_PROFILE)) { $env:AWS_PROFILE = $AWS_PROFILE.Trim() }
  cdk @bootstrapArgs
} else {
  Write-Host "Environment already bootstrapped. No action needed."
}

Pop-Location


