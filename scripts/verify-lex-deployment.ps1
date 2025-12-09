<#
.SYNOPSIS
    Verifies Lex bot deployments and SSM parameters.

.DESCRIPTION
    This script checks if Lex bots are deployed and their corresponding SSM parameters
    exist and contain valid values.

.PARAMETER Project
    The project name (e.g., "ocfo")

.PARAMETER Environment
    The environment name (e.g., "dev", "staging", "prod")

.PARAMETER Domain
    The domain to verify (oft, ofos, ocio)

.PARAMETER Region
    AWS region (default: us-east-1)

.PARAMETER Profile
    AWS CLI profile to use (optional)

.EXAMPLE
    .\verify-lex-deployment.ps1 -Project ocfo -Environment dev -Domain oft

.EXAMPLE
    .\verify-lex-deployment.ps1 -Project ocfo -Environment prod -Domain ocio -Profile production
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [string]$Environment,

    [Parameter(Mandatory = $true)]
    [ValidateSet("oft", "ofos", "ocio")]
    [string]$Domain,

    [Parameter(Mandatory = $false)]
    [string]$Region = "us-east-1",

    [Parameter(Mandatory = $false)]
    [string]$Profile = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Write-Status {
    param([string]$Message, [string]$Type = "Info")
    $timestamp = Get-Date -Format "HH:mm:ss"
    switch ($Type) {
        "Info"    { Write-Host "[$timestamp] $Message" -ForegroundColor Cyan }
        "Success" { Write-Host "[$timestamp] [OK] $Message" -ForegroundColor Green }
        "Warning" { Write-Host "[$timestamp] [WARN] $Message" -ForegroundColor Yellow }
        "Error"   { Write-Host "[$timestamp] [FAIL] $Message" -ForegroundColor Red }
        "Debug"   { Write-Host "[$timestamp] $Message" -ForegroundColor Gray }
    }
}

function Get-AwsCliArgs {
    $args = @("--region", $Region, "--output", "json")
    if ($Profile) {
        $args += @("--profile", $Profile)
    }
    return $args
}

# SSM Parameter Specifications per domain
$DomainSpecs = @{
    oft = @(
        @{ Key = "lex_oft_ccu_faq"; ParamSuffix = "lex/oft/ccu/faq/alias"; BotSuffix = "OFT-CCU-FAQ-Bot" }
        @{ Key = "lex_oft_ccu_reference_number"; ParamSuffix = "lex/oft/ccu/reference-number/alias"; BotSuffix = "OFT-CCU-GetReferenceNumber" }
        @{ Key = "lex_oft_ccu_language"; ParamSuffix = "lex/oft/ccu/language/alias"; BotSuffix = "OFT-CCU-Language-Selection" }
        @{ Key = "lex_oft_ccu_menu"; ParamSuffix = "lex/oft/ccu/menu/alias"; BotSuffix = "OFT-CCU-MenuSelection" }
        @{ Key = "lex_oft_ccu_callback"; ParamSuffix = "lex/oft/ccu/callback/alias"; BotSuffix = "CallBack-Bot-CCU" }
        @{ Key = "lex_oft_ccu_survey"; ParamSuffix = "lex/oft/ccu/survey/alias"; BotSuffix = "PostCall-SurveyBot-CCU" }
        @{ Key = "lex_oft_ccu_sms"; ParamSuffix = "lex/oft/ccu/sms/alias"; BotSuffix = "OFT-CCU-SMS-Bot" }
        @{ Key = "lex_oft_uproperty_menu"; ParamSuffix = "lex/oft/uproperty/menu/alias"; BotSuffix = "OFT-UProperty-MenuSelection" }
        @{ Key = "lex_oft_uproperty_letters_submenu"; ParamSuffix = "lex/oft/uproperty/letters-submenu/alias"; BotSuffix = "OFT-UProperty-LettersSubMenu" }
        @{ Key = "lex_oft_uproperty_getletterid"; ParamSuffix = "lex/oft/uproperty/getletterid/alias"; BotSuffix = "OFT-UProperty-GetLetterID" }
        @{ Key = "lex_oft_uproperty_callback"; ParamSuffix = "lex/oft/uproperty/callback/alias"; BotSuffix = "CallBack-Bot-UProperty" }
        @{ Key = "lex_oft_uproperty_survey"; ParamSuffix = "lex/oft/uproperty/survey/alias"; BotSuffix = "PostCall-SurveyBot-UProperty" }
        @{ Key = "lex_oft_uproperty_sms"; ParamSuffix = "lex/oft/uproperty/sms/alias"; BotSuffix = "SendSMS-Bot-UProperty" }
        @{ Key = "lex_oft_uproperty_sms_agent"; ParamSuffix = "lex/oft/uproperty/sms-agent/alias"; BotSuffix = "OFT-UProperty-SMS-ConnectAgent" }
    )
    ofos = @(
        @{ Key = "lex_ofos_difs_menu"; ParamSuffix = "lex/ofos/difs/menu/alias"; BotSuffix = "DIFS-Menu-Selection" }
        @{ Key = "lex_ofos_difs_faq"; ParamSuffix = "lex/ofos/difs/faq/alias"; BotSuffix = "DIFS-FAQ-Bot" }
        @{ Key = "lex_ofos_difs_callback"; ParamSuffix = "lex/ofos/difs/callback/alias"; BotSuffix = "CallBack-Bot-DIFS" }
        @{ Key = "lex_ofos_difs_survey"; ParamSuffix = "lex/ofos/difs/survey/alias"; BotSuffix = "PostCall-SurveyBot-DIFS" }
        @{ Key = "lex_ofos_difs_sms"; ParamSuffix = "lex/ofos/difs/sms/alias"; BotSuffix = "SendSMS-Bot-DIFS" }
    )
    ocio = @(
        @{ Key = "lex_ocio_sd_menu"; ParamSuffix = "lex/ocio/sd/menu/alias"; BotSuffix = "SD-Menu-Selection" }
        @{ Key = "lex_ocio_sd_faq"; ParamSuffix = "lex/ocio/sd/faq/alias"; BotSuffix = "ServiceDesk-FAQ-Bot" }
        @{ Key = "lex_ocio_sd_ticket_details"; ParamSuffix = "lex/ocio/sd/ticket-details/alias"; BotSuffix = "ServiceDesk-CollectTicketDetails" }
        @{ Key = "lex_ocio_sd_other_help"; ParamSuffix = "lex/ocio/sd/other-help/alias"; BotSuffix = "SD-OtherHelp" }
        @{ Key = "lex_ocio_sd_ticket_status"; ParamSuffix = "lex/ocio/sd/ticket-status/alias"; BotSuffix = "SD-TicketNumberStatus" }
        @{ Key = "lex_ocio_sd_callback"; ParamSuffix = "lex/ocio/sd/callback/alias"; BotSuffix = "CallBack-Bot-SD" }
        @{ Key = "lex_ocio_sd_survey"; ParamSuffix = "lex/ocio/sd/survey/alias"; BotSuffix = "PostCall-SurveyBot-SD" }
        @{ Key = "lex_ocio_sd_sms"; ParamSuffix = "lex/ocio/sd/sms/alias"; BotSuffix = "SendSMS-Bot-SD" }
    )
}

Write-Host ""
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host "Lex Deployment Verification" -ForegroundColor Magenta
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host ""
Write-Status "Project: $Project"
Write-Status "Environment: $Environment"
Write-Status "Domain: $Domain"
Write-Status "Region: $Region"
Write-Host ""

# Get account ID
$cliArgs = @("sts", "get-caller-identity") + (Get-AwsCliArgs)
$identity = & aws @cliArgs 2>&1 | ConvertFrom-Json
$accountId = $identity.Account
Write-Status "AWS Account: $accountId"
Write-Host ""

# Get all bots in the account
Write-Status "Fetching Lex bots..."
$cliArgs = @("lexv2-models", "list-bots", "--max-results", "100") + (Get-AwsCliArgs)
$botsResult = & aws @cliArgs 2>&1 | ConvertFrom-Json
$allBots = @{}
foreach ($bot in $botsResult.botSummaries) {
    $allBots[$bot.botName] = $bot
}
Write-Status "Found $($allBots.Count) Lex bots in account"
Write-Host ""

# Check each expected bot
$specs = $DomainSpecs[$Domain]
$results = @()

Write-Host "Checking $($specs.Count) expected bots for domain '$Domain'..." -ForegroundColor Cyan
Write-Host ""

foreach ($spec in $specs) {
    $botName = "$($spec.BotSuffix)-$Project-$Environment"
    $paramPath = "/connect/$Project/$Environment/$($spec.ParamSuffix)"
    
    $result = [PSCustomObject]@{
        Key = $spec.Key
        BotName = $botName
        ParamPath = $paramPath
        BotExists = $false
        BotId = ""
        BotStatus = ""
        ParamExists = $false
        ParamValue = ""
        AliasValid = $false
    }
    
    # Check if bot exists
    if ($allBots.ContainsKey($botName)) {
        $result.BotExists = $true
        $result.BotId = $allBots[$botName].botId
        $result.BotStatus = $allBots[$botName].botStatus
        Write-Status "Bot found: $botName (ID: $($result.BotId), Status: $($result.BotStatus))" -Type Success
    } else {
        Write-Status "Bot NOT found: $botName" -Type Error
    }
    
    # Check SSM parameter
    try {
        $cliArgs = @("ssm", "get-parameter", "--name", $paramPath) + (Get-AwsCliArgs)
        $paramResult = & aws @cliArgs 2>&1 | ConvertFrom-Json
        $result.ParamExists = $true
        $result.ParamValue = $paramResult.Parameter.Value
        
        # Validate alias ARN format
        if ($result.ParamValue -match "^arn:aws:lex:.*:bot-alias/.*/.+$") {
            $result.AliasValid = $true
            Write-Status "SSM param valid: $paramPath" -Type Success
        } else {
            Write-Status "SSM param invalid format: $paramPath = $($result.ParamValue)" -Type Warning
        }
    } catch {
        if ($_ -match "ParameterNotFound") {
            Write-Status "SSM param NOT found: $paramPath" -Type Error
        } else {
            Write-Status "SSM param error: $paramPath - $_" -Type Error
        }
    }
    
    $results += $result
}

# Summary
Write-Host ""
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host "Verification Summary" -ForegroundColor Magenta
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host ""

$botsFound = ($results | Where-Object { $_.BotExists }).Count
$paramsFound = ($results | Where-Object { $_.ParamExists }).Count
$aliasesValid = ($results | Where-Object { $_.AliasValid }).Count
$total = $results.Count

Write-Host "Bots:       $botsFound / $total" -ForegroundColor $(if ($botsFound -eq $total) { "Green" } else { "Yellow" })
Write-Host "SSM Params: $paramsFound / $total" -ForegroundColor $(if ($paramsFound -eq $total) { "Green" } else { "Yellow" })
Write-Host "Valid ARNs: $aliasesValid / $total" -ForegroundColor $(if ($aliasesValid -eq $total) { "Green" } else { "Yellow" })
Write-Host ""

# Show missing items
$missingBots = $results | Where-Object { -not $_.BotExists }
$missingParams = $results | Where-Object { -not $_.ParamExists }

if ($missingBots.Count -gt 0) {
    Write-Host "Missing Bots:" -ForegroundColor Red
    foreach ($item in $missingBots) {
        Write-Host "  - $($item.BotName)" -ForegroundColor Red
    }
    Write-Host ""
}

if ($missingParams.Count -gt 0) {
    Write-Host "Missing SSM Parameters:" -ForegroundColor Red
    foreach ($item in $missingParams) {
        Write-Host "  - $($item.ParamPath)" -ForegroundColor Red
    }
    Write-Host ""
}

# Output results as table for detailed view
Write-Host "Detailed Results:" -ForegroundColor Cyan
$results | Format-Table -Property Key, BotExists, ParamExists, AliasValid, BotId -AutoSize

# Exit code based on results
if ($botsFound -eq $total -and $paramsFound -eq $total -and $aliasesValid -eq $total) {
    Write-Host "All checks passed!" -ForegroundColor Green
    exit 0
} else {
    Write-Host "Some checks failed. Run deploy-lex-bots.ps1 to fix." -ForegroundColor Yellow
    exit 1
}

