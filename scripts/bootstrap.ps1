param(
  [string]$Region = "us-east-1",
  [string]$Account = "043037169024"
)

$ErrorActionPreference = "Stop"

$root = Get-Location
$venvPath = Join-Path $root ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"

# Create venv only if it doesn't exist
if (-not (Test-Path $venvPython)) {
  python -m venv .venv
}

# Activate venv if not already active or not this one
if (-not $env:VIRTUAL_ENV -or ($env:VIRTUAL_ENV -ne $venvPath)) {
  & .\.venv\Scripts\Activate.ps1
}

# Use python -m pip to avoid Windows file lock issues
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Set-Location infra
python -m pip install -r requirements.txt

$env:CDK_DEFAULT_ACCOUNT = $Account
$env:CDK_DEFAULT_REGION = $Region

cdk bootstrap aws://$Account/$Region


