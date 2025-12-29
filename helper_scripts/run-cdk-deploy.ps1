# =============================================================================
# CDK Deployment Script for Connect Resources
# Environment: dev
# Account: 451949150028
# Region: us-east-1
# =============================================================================

# Set AWS Profile
$env:AWS_PROFILE = "scai_stage"

# Set Account and Region
$env:AWS_ACCOUNT_ID = "451949150028"
$env:CDK_DEFAULT_ACCOUNT = "451949150028"
$env:AWS_REGION = "us-east-1"
$env:CDK_DEFAULT_REGION = "us-east-1"

# Set Environment
$env:ENVIRONMENT = "dev"

# Set Code Connection (for Pipeline)
$env:CODESTAR_CONNECTION_ARN = "arn:aws:codeconnections:us-east-1:451949150028:connection/f50e341b-423a-4057-a9a1-5de61fbe8768"
$env:REPOSITORY_FULL_NAME = "yousuf7474/connect-project-cdk"
$env:REPOSITORY_BRANCH = "dev"

# Enable KMS
$env:USE_KMS = "true"

# Suppress Node.js version warnings for jsii
$env:JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION = "true"

# =============================================================================
# KMS Keys for each instance
# Format: {INSTANCE}_S3_KMS_KEY_ARN and {INSTANCE}_DEFAULT_KMS_KEY_ARN
# =============================================================================

# OTR-AWS-DEV KMS Keys
$env:OTR_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/71110c6c-2edc-4fe5-83d0-252d0fa53642"
$env:OTR_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/6f21ef5b-c4f7-490e-8e01-6dff11eab7a9"

# OFT-AWS-DEV KMS Keys
$env:OFT_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/5ac5169a-6577-4301-815b-42a7dc26225f"
$env:OFT_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/249a13fe-b3be-439c-b300-504c5663266b"

# OFOS-AWS-DEV KMS Keys
$env:OFOS_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/85b34905-a977-450e-9406-bad357b1a667"
$env:OFOS_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/dbd06e27-53b1-4c88-a72f-8a172177c6a6"

# OCIO-AWS-DEV KMS Keys
$env:OCIO_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/9f20f06d-5cab-4732-89b7-f02a7eccb6d2"
$env:OCIO_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:043037169024:key/ff5d8709-f069-4e81-a6d1-5224af983389"

# =============================================================================
# Connect Instance IDs and ARNs
# Format: {PROJECT}_{ENVIRONMENT}_CONNECT_INSTANCE_ID and _CONNECT_INSTANCE_ARN
# Projects: otr-aws, oft-aws, ofos-aws, ocio-aws
# =============================================================================

# OTR-AWS Connect Instance
$env:OTR_AWS_DEV_CONNECT_INSTANCE_ID = "fed579a9-e4c7-406f-bcc6-30e16433e001"
$env:OTR_AWS_DEV_CONNECT_INSTANCE_ARN = "arn:aws:connect:us-east-1:451949150028:instance/fed579a9-e4c7-406f-bcc6-30e16433e001"

# OFT-AWS Connect Instance
$env:OFT_AWS_DEV_CONNECT_INSTANCE_ID = "2ff334de-3e41-4577-9064-689666d2e2bc"
$env:OFT_AWS_DEV_CONNECT_INSTANCE_ARN = "arn:aws:connect:us-east-1:451949150028:instance/2ff334de-3e41-4577-9064-689666d2e2bc"

# OFOS-AWS Connect Instance
$env:OFOS_AWS_DEV_CONNECT_INSTANCE_ID = "b91a1ef8-cf87-4184-b5ca-2eccc581a2da"
$env:OFOS_AWS_DEV_CONNECT_INSTANCE_ARN = "arn:aws:connect:us-east-1:451949150028:instance/b91a1ef8-cf87-4184-b5ca-2eccc581a2da"

# OCIO-AWS Connect Instance
$env:OCIO_AWS_DEV_CONNECT_INSTANCE_ID = "36ca5f84-4736-420b-841d-b8fd6567ee42"
$env:OCIO_AWS_DEV_CONNECT_INSTANCE_ARN = "arn:aws:connect:us-east-1:451949150028:instance/36ca5f84-4736-420b-841d-b8fd6567ee42"

# =============================================================================
# Bedrock Knowledge Base IDs (for SSM parameter seeding)
# These will be used to populate SSM parameters for Lex bot integrations
# =============================================================================

$env:BEDROCK_KB_OFT_ID = "YXVYGY9JHG"
$env:BEDROCK_KB_OFOS_ID = "EMEZWCYMMW"
$env:BEDROCK_KB_OCIO_ID = "40QOUN7AZR"

# =============================================================================
# Print Configuration Summary
# =============================================================================

Write-Host "==========================================="
Write-Host "CDK Deployment Configuration"
Write-Host "==========================================="
Write-Host "AWS Profile:     $env:AWS_PROFILE"
Write-Host "Account ID:      $env:AWS_ACCOUNT_ID"
Write-Host "Region:          $env:AWS_REGION"
Write-Host "Environment:     $env:ENVIRONMENT"
Write-Host "Use KMS:         $env:USE_KMS"
Write-Host ""
Write-Host "Connect Instances:"
Write-Host "  OTR:  $env:OTR_AWS_DEV_CONNECT_INSTANCE_ID"
Write-Host "  OFT:  $env:OFT_AWS_DEV_CONNECT_INSTANCE_ID"
Write-Host "  OFOS: $env:OFOS_AWS_DEV_CONNECT_INSTANCE_ID"
Write-Host "  OCIO: $env:OCIO_AWS_DEV_CONNECT_INSTANCE_ID"
Write-Host ""
Write-Host "Bedrock Knowledge Bases:"
Write-Host "  OFT:  $env:BEDROCK_KB_OFT_ID"
Write-Host "  OFOS: $env:BEDROCK_KB_OFOS_ID"
Write-Host "  OCIO: $env:BEDROCK_KB_OCIO_ID"
Write-Host "==========================================="

# =============================================================================
# Change to infra directory and run CDK
# =============================================================================

Write-Host ""
Write-Host "Changing to infra directory..."
Push-Location -Path "infra"

try {
    # Install dependencies if needed
    if (-not (Test-Path ".venv")) {
        Write-Host "Creating Python virtual environment..."
        python -m venv .venv
    }
    
    # Activate virtual environment
    Write-Host "Activating virtual environment..."
    & ".\.venv\Scripts\Activate.ps1"
    
    # Install requirements
    Write-Host "Installing Python dependencies..."
    pip install -r requirements.txt --quiet
    
    # Run CDK bootstrap
    Write-Host ""
    Write-Host "===========================================" -ForegroundColor Cyan
    Write-Host "Running CDK Bootstrap..." -ForegroundColor Cyan
    Write-Host "===========================================" -ForegroundColor Cyan
    cdk bootstrap --profile $env:AWS_PROFILE
    
    if ($LASTEXITCODE -ne 0) {
        Write-Host "CDK bootstrap failed with exit code $LASTEXITCODE" -ForegroundColor Red
        exit $LASTEXITCODE
    }
    
    # Run CDK synth to validate
    Write-Host ""
    Write-Host "===========================================" -ForegroundColor Cyan
    Write-Host "Running CDK Synth..." -ForegroundColor Cyan
    Write-Host "===========================================" -ForegroundColor Cyan
    cdk synth --profile $env:AWS_PROFILE
    
    # If synth succeeds, deploy
    if ($LASTEXITCODE -eq 0) {
        Write-Host ""
        Write-Host "===========================================" -ForegroundColor Cyan
        Write-Host "Running CDK Deploy (All Stacks)..." -ForegroundColor Cyan
        Write-Host "===========================================" -ForegroundColor Cyan
        cdk deploy --all --profile $env:AWS_PROFILE --require-approval never
    } else {
        Write-Host "CDK synth failed with exit code $LASTEXITCODE" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}
finally {
    Pop-Location
}

Write-Host ""
Write-Host "Done!"

