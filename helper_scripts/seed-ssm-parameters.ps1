# =============================================================================
# SSM Parameter Seeding Script
# Seeds Connect instance IDs/ARNs and Bedrock KB ARNs to SSM Parameter Store
# Run this BEFORE running the CDK deployment
# =============================================================================

param(
    [string]$Profile = "scai_stage",
    [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Continue"

Write-Host "==========================================="
Write-Host "Seeding SSM Parameters"
Write-Host "Profile: $Profile"
Write-Host "Region: $Region"
Write-Host "==========================================="

function Put-SSMParameter {
    param(
        [string]$Name,
        [string]$Value,
        [string]$Description
    )
    
    Write-Host "  Setting: $Name" -NoNewline
    
    # Use Start-Process to run AWS CLI and capture output
    $pinfo = New-Object System.Diagnostics.ProcessStartInfo
    $pinfo.FileName = "aws"
    $pinfo.RedirectStandardError = $true
    $pinfo.RedirectStandardOutput = $true
    $pinfo.UseShellExecute = $false
    $pinfo.Arguments = "ssm put-parameter --name `"$Name`" --value `"$Value`" --type String --overwrite --description `"$Description`" --profile $Profile --region $Region --no-cli-pager"
    
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $pinfo
    $p.Start() | Out-Null
    $stdout = $p.StandardOutput.ReadToEnd()
    $stderr = $p.StandardError.ReadToEnd()
    $p.WaitForExit()
    
    if ($p.ExitCode -eq 0) {
        Write-Host " OK" -ForegroundColor Green
    } else {
        Write-Host " FAILED" -ForegroundColor Red
        if ($stderr) {
            Write-Host "    Error: $stderr" -ForegroundColor Red
        }
    }
}

function Get-SSMParameterValue {
    param(
        [string]$Name
    )
    
    $pinfo = New-Object System.Diagnostics.ProcessStartInfo
    $pinfo.FileName = "aws"
    $pinfo.RedirectStandardError = $true
    $pinfo.RedirectStandardOutput = $true
    $pinfo.UseShellExecute = $false
    $pinfo.Arguments = "ssm get-parameter --name `"$Name`" --profile $Profile --region $Region --query Parameter.Value --output text"
    
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $pinfo
    $p.Start() | Out-Null
    $stdout = $p.StandardOutput.ReadToEnd().Trim()
    $p.WaitForExit()
    
    if ($p.ExitCode -eq 0 -and $stdout) {
        return $stdout
    }
    
    return $null
}

# =============================================================================
# Connect Instance Parameters
# =============================================================================

Write-Host ""
Write-Host "Setting Connect Instance Parameters..."

# OTR-AWS-DEV
Put-SSMParameter -Name "/connect/otr-aws/dev/instance/id" -Value "fed579a9-e4c7-406f-bcc6-30e16433e001" -Description "OTR Connect Instance ID"
Put-SSMParameter -Name "/connect/otr-aws/dev/instance/arn" -Value "arn:aws:connect:us-east-1:451949150028:instance/fed579a9-e4c7-406f-bcc6-30e16433e001" -Description "OTR Connect Instance ARN"

# OFT-AWS-DEV
Put-SSMParameter -Name "/connect/oft-aws/dev/instance/id" -Value "2ff334de-3e41-4577-9064-689666d2e2bc" -Description "OFT Connect Instance ID"
Put-SSMParameter -Name "/connect/oft-aws/dev/instance/arn" -Value "arn:aws:connect:us-east-1:451949150028:instance/2ff334de-3e41-4577-9064-689666d2e2bc" -Description "OFT Connect Instance ARN"

# OFOS-AWS-DEV
Put-SSMParameter -Name "/connect/ofos-aws/dev/instance/id" -Value "b91a1ef8-cf87-4184-b5ca-2eccc581a2da" -Description "OFOS Connect Instance ID"
Put-SSMParameter -Name "/connect/ofos-aws/dev/instance/arn" -Value "arn:aws:connect:us-east-1:451949150028:instance/b91a1ef8-cf87-4184-b5ca-2eccc581a2da" -Description "OFOS Connect Instance ARN"

# OCIO-AWS-DEV
Put-SSMParameter -Name "/connect/ocio-aws/dev/instance/id" -Value "36ca5f84-4736-420b-841d-b8fd6567ee42" -Description "OCIO Connect Instance ID"
Put-SSMParameter -Name "/connect/ocio-aws/dev/instance/arn" -Value "arn:aws:connect:us-east-1:451949150028:instance/36ca5f84-4736-420b-841d-b8fd6567ee42" -Description "OCIO Connect Instance ARN"

# =============================================================================
# Bedrock Knowledge Base ARN Parameters
# =============================================================================

Write-Host ""
Write-Host "Setting Bedrock Knowledge Base Parameters..."

# OFT Bedrock KB
Put-SSMParameter -Name "/connect/oft-aws/dev/bedrock/kb/oft/arn" -Value "arn:aws:bedrock:us-east-1:451949150028:knowledge-base/YXVYGY9JHG" -Description "OFT Bedrock Knowledge Base ARN"
Put-SSMParameter -Name "/connect/oft-aws-test/bedrock/knowledge-bases/oft/arn" -Value "arn:aws:bedrock:us-east-1:451949150028:knowledge-base/YXVYGY9JHG" -Description "OFT Bedrock Knowledge Base ARN"

# OFOS Bedrock KB
Put-SSMParameter -Name "/connect/ofos-aws/dev/bedrock/kb/ofos/arn" -Value "arn:aws:bedrock:us-east-1:451949150028:knowledge-base/EMEZWCYMMW" -Description "OFOS Bedrock Knowledge Base ARN"
Put-SSMParameter -Name "/connect/ofos-aws-test/bedrock/knowledge-bases/ofos/arn" -Value "arn:aws:bedrock:us-east-1:451949150028:knowledge-base/EMEZWCYMMW" -Description "OFOS Bedrock Knowledge Base ARN"

# OCIO Bedrock KB
Put-SSMParameter -Name "/connect/ocio-aws/dev/bedrock/kb/ocio/arn" -Value "arn:aws:bedrock:us-east-1:451949150028:knowledge-base/40QOUN7AZR" -Description "OCIO Bedrock Knowledge Base ARN"
Put-SSMParameter -Name "/connect/ocio-aws-test/bedrock/knowledge-bases/ocio/arn" -Value "arn:aws:bedrock:us-east-1:451949150028:knowledge-base/40QOUN7AZR" -Description "OCIO Bedrock Knowledge Base ARN"

# =============================================================================
# Verify Parameters
# =============================================================================

Write-Host ""
Write-Host "Verifying SSM Parameters..."

$params = @(
    "/connect/otr-aws/dev/instance/id",
    "/connect/oft-aws/dev/instance/id",
    "/connect/ofos-aws/dev/instance/id",
    "/connect/ocio-aws/dev/instance/id",
    "/connect/oft-aws/dev/bedrock/kb/oft/arn",
    "/connect/ofos-aws/dev/bedrock/kb/ofos/arn",
    "/connect/ocio-aws/dev/bedrock/kb/ocio/arn"
)

foreach ($param in $params) {
    $value = Get-SSMParameterValue -Name $param
    if ($value) {
        Write-Host "  $param = $value" -ForegroundColor Green
    } else {
        Write-Host "  $param = NOT FOUND" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "==========================================="
Write-Host "SSM Parameter seeding complete!"
Write-Host "You can now run: .\run-cdk-deploy.ps1"
Write-Host "==========================================="
