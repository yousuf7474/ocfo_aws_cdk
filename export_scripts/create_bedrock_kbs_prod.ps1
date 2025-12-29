# PowerShell script to create Bedrock Knowledge Bases for production
# This script calls the Python deployment script

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Creating Bedrock Knowledge Bases for Production" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

# Check if Python is available
try {
    $pythonVersion = python --version 2>&1
    Write-Host "Python found: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "Error: Python is not installed or not in PATH" -ForegroundColor Red
    exit 1
}

# Check if AWS CLI is available
try {
    $awsVersion = aws --version 2>&1
    Write-Host "AWS CLI found: $awsVersion" -ForegroundColor Green
} catch {
    Write-Host "Error: AWS CLI is not installed or not in PATH" -ForegroundColor Red
    exit 1
}

# Verify AWS profile exists
$profile = "ocfo_prod"
try {
    $profileCheck = aws configure list-profiles 2>&1
    if ($profileCheck -notcontains $profile) {
        Write-Host "Warning: AWS profile '$profile' not found in configured profiles" -ForegroundColor Yellow
        Write-Host "Available profiles: $profileCheck" -ForegroundColor Yellow
    } else {
        Write-Host "AWS profile '$profile' found" -ForegroundColor Green
    }
} catch {
    Write-Host "Warning: Could not verify AWS profile" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Running Python deployment script..." -ForegroundColor Cyan
Write-Host ""

# Run the Python script
$scriptPath = Join-Path $PSScriptRoot "create_bedrock_kbs_prod.py"

if (-not (Test-Path $scriptPath)) {
    Write-Host "Error: Script not found at $scriptPath" -ForegroundColor Red
    exit 1
}

python $scriptPath

if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "Deployment failed with exit code $LASTEXITCODE" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Deployment script completed successfully!" -ForegroundColor Green

