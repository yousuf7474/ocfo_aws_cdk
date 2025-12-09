<#
.SYNOPSIS
    Lists all Lex bot SSM parameters that would be created for a given domain.

.DESCRIPTION
    This utility script displays all the SSM parameters that will be created when
    deploying Lex bots for a specific domain. Useful for planning and verification.

.PARAMETER Project
    The project name (e.g., "ocfo")

.PARAMETER Environment
    The environment name (e.g., "dev", "staging", "prod")

.PARAMETER Domain
    The domain to list parameters for (oft, ofos, ocio, or "all")

.EXAMPLE
    .\list-lex-ssm-params.ps1 -Project ocfo -Environment dev -Domain oft

.EXAMPLE
    .\list-lex-ssm-params.ps1 -Project ocfo -Environment prod -Domain all
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [string]$Environment,

    [Parameter(Mandatory = $false)]
    [ValidateSet("oft", "ofos", "ocio", "all")]
    [string]$Domain = "all"
)

# SSM Parameter Specifications (from lex_specs.py)
$AllParams = @{
    oft = @(
        # OFT-CCU
        @{ Key = "lex_oft_ccu_faq"; ParamSuffix = "lex/oft/ccu/faq/alias"; Bot = "OFT-CCU-FAQ-Bot" }
        @{ Key = "lex_oft_ccu_reference_number"; ParamSuffix = "lex/oft/ccu/reference-number/alias"; Bot = "OFT-CCU-GetReferenceNumber" }
        @{ Key = "lex_oft_ccu_language"; ParamSuffix = "lex/oft/ccu/language/alias"; Bot = "OFT-CCU-Language-Selection" }
        @{ Key = "lex_oft_ccu_menu"; ParamSuffix = "lex/oft/ccu/menu/alias"; Bot = "OFT-CCU-MenuSelection" }
        @{ Key = "lex_oft_ccu_callback"; ParamSuffix = "lex/oft/ccu/callback/alias"; Bot = "CallBack-Bot-CCU" }
        @{ Key = "lex_oft_ccu_survey"; ParamSuffix = "lex/oft/ccu/survey/alias"; Bot = "PostCall-SurveyBot-CCU" }
        @{ Key = "lex_oft_ccu_sms"; ParamSuffix = "lex/oft/ccu/sms/alias"; Bot = "OFT-CCU-SMS-Bot" }
        # OFT-UProperty
        @{ Key = "lex_oft_uproperty_menu"; ParamSuffix = "lex/oft/uproperty/menu/alias"; Bot = "OFT-UProperty-MenuSelection" }
        @{ Key = "lex_oft_uproperty_letters_submenu"; ParamSuffix = "lex/oft/uproperty/letters-submenu/alias"; Bot = "OFT-UProperty-LettersSubMenu" }
        @{ Key = "lex_oft_uproperty_getletterid"; ParamSuffix = "lex/oft/uproperty/getletterid/alias"; Bot = "OFT-UProperty-GetLetterID" }
        @{ Key = "lex_oft_uproperty_callback"; ParamSuffix = "lex/oft/uproperty/callback/alias"; Bot = "CallBack-Bot-UProperty" }
        @{ Key = "lex_oft_uproperty_survey"; ParamSuffix = "lex/oft/uproperty/survey/alias"; Bot = "PostCall-SurveyBot-UProperty" }
        @{ Key = "lex_oft_uproperty_sms"; ParamSuffix = "lex/oft/uproperty/sms/alias"; Bot = "SendSMS-Bot-UProperty" }
        @{ Key = "lex_oft_uproperty_sms_agent"; ParamSuffix = "lex/oft/uproperty/sms-agent/alias"; Bot = "OFT-UProperty-SMS-ConnectAgent" }
    )
    ofos = @(
        @{ Key = "lex_ofos_difs_menu"; ParamSuffix = "lex/ofos/difs/menu/alias"; Bot = "DIFS-Menu-Selection" }
        @{ Key = "lex_ofos_difs_faq"; ParamSuffix = "lex/ofos/difs/faq/alias"; Bot = "DIFS-FAQ-Bot" }
        @{ Key = "lex_ofos_difs_callback"; ParamSuffix = "lex/ofos/difs/callback/alias"; Bot = "CallBack-Bot-DIFS" }
        @{ Key = "lex_ofos_difs_survey"; ParamSuffix = "lex/ofos/difs/survey/alias"; Bot = "PostCall-SurveyBot-DIFS" }
        @{ Key = "lex_ofos_difs_sms"; ParamSuffix = "lex/ofos/difs/sms/alias"; Bot = "SendSMS-Bot-DIFS" }
    )
    ocio = @(
        @{ Key = "lex_ocio_sd_menu"; ParamSuffix = "lex/ocio/sd/menu/alias"; Bot = "SD-Menu-Selection" }
        @{ Key = "lex_ocio_sd_faq"; ParamSuffix = "lex/ocio/sd/faq/alias"; Bot = "ServiceDesk-FAQ-Bot" }
        @{ Key = "lex_ocio_sd_ticket_details"; ParamSuffix = "lex/ocio/sd/ticket-details/alias"; Bot = "ServiceDesk-CollectTicketDetails" }
        @{ Key = "lex_ocio_sd_other_help"; ParamSuffix = "lex/ocio/sd/other-help/alias"; Bot = "SD-OtherHelp" }
        @{ Key = "lex_ocio_sd_ticket_status"; ParamSuffix = "lex/ocio/sd/ticket-status/alias"; Bot = "SD-TicketNumberStatus" }
        @{ Key = "lex_ocio_sd_callback"; ParamSuffix = "lex/ocio/sd/callback/alias"; Bot = "CallBack-Bot-SD" }
        @{ Key = "lex_ocio_sd_survey"; ParamSuffix = "lex/ocio/sd/survey/alias"; Bot = "PostCall-SurveyBot-SD" }
        @{ Key = "lex_ocio_sd_sms"; ParamSuffix = "lex/ocio/sd/sms/alias"; Bot = "SendSMS-Bot-SD" }
    )
}

function Format-ParamTable {
    param(
        [string]$DomainName,
        [array]$Params
    )
    
    Write-Host ""
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host "Domain: $($DomainName.ToUpper())" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "SSM Parameters:" -ForegroundColor Yellow
    Write-Host ""
    
    foreach ($param in $Params) {
        $fullPath = "/connect/$Project/$Environment/$($param.ParamSuffix)"
        $botName = "$($param.Bot)-$Project-$Environment"
        Write-Host "  Parameter: " -NoNewline -ForegroundColor White
        Write-Host $fullPath -ForegroundColor Green
        Write-Host "       Key: " -NoNewline -ForegroundColor White
        Write-Host $param.Key -ForegroundColor Gray
        Write-Host "       Bot: " -NoNewline -ForegroundColor White
        Write-Host $botName -ForegroundColor Gray
        Write-Host ""
    }
    
    Write-Host "Total: $($Params.Count) parameters" -ForegroundColor Yellow
    Write-Host ""
}

# Display header
Write-Host ""
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host "Lex Bot SSM Parameter Reference" -ForegroundColor Magenta
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host ""
Write-Host "Project:     $Project" -ForegroundColor White
Write-Host "Environment: $Environment" -ForegroundColor White
Write-Host "Domain:      $Domain" -ForegroundColor White

$totalParams = 0

if ($Domain -eq "all") {
    foreach ($domainName in @("oft", "ofos", "ocio")) {
        $params = $AllParams[$domainName]
        Format-ParamTable -DomainName $domainName -Params $params
        $totalParams += $params.Count
    }
} else {
    $params = $AllParams[$Domain]
    Format-ParamTable -DomainName $Domain -Params $params
    $totalParams = $params.Count
}

Write-Host "=============================================" -ForegroundColor Magenta
Write-Host "Grand Total: $totalParams SSM parameters" -ForegroundColor Magenta
Write-Host "=============================================" -ForegroundColor Magenta
Write-Host ""

# Export as CSV option
Write-Host "To export as CSV, run:" -ForegroundColor Gray
Write-Host '  $params = @(); foreach ($d in @("oft","ofos","ocio")) { foreach ($p in $AllParams[$d]) { $params += [PSCustomObject]@{Domain=$d; Key=$p.Key; ParamSuffix=$p.ParamSuffix; Bot=$p.Bot; FullPath="/connect/' + $Project + '/' + $Environment + '/$($p.ParamSuffix)"} } }; $params | Export-Csv -Path "lex-params.csv" -NoTypeInformation' -ForegroundColor DarkGray
Write-Host ""

