<#
.SYNOPSIS
    Deploys Amazon Lex V2 bots from exports and publishes SSM parameters.

.DESCRIPTION
    This script imports Lex bot exports from the lex_bots directory, creates bot versions
    and aliases, then publishes SSM parameters with the alias ARNs for use by Connect flows.

.PARAMETER Project
    The project name (e.g., "ocfo")

.PARAMETER Environment
    The environment name (e.g., "dev", "staging", "prod")

.PARAMETER Domain
    The domain to deploy bots for (oft, ofos, ocio)

.PARAMETER Region
    AWS region (default: us-east-1)

.PARAMETER Profile
    AWS CLI profile to use (optional)

.PARAMETER DryRun
    If specified, shows what would be deployed without making changes

.PARAMETER Force
    If specified, overwrites existing bots with the same name

.EXAMPLE
    .\deploy-lex-bots.ps1 -Project ocfo -Environment dev -Domain oft

.EXAMPLE
    .\deploy-lex-bots.ps1 -Project ocfo -Environment prod -Domain ocio -Profile production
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
    [string]$Profile = "",

    [Parameter(Mandatory = $false)]
    [switch]$DryRun,

    [Parameter(Mandatory = $false)]
    [switch]$Force
)

# Use Continue to prevent PowerShell from treating AWS CLI stderr as terminating errors
# We check $LASTEXITCODE manually for error handling
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

#region Helper Functions
function Write-Status {
    param([string]$Message, [string]$Type = "Info")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    switch ($Type) {
        "Info"    { Write-Host "[$timestamp] [INFO] $Message" -ForegroundColor Cyan }
        "Success" { Write-Host "[$timestamp] [SUCCESS] $Message" -ForegroundColor Green }
        "Warning" { Write-Host "[$timestamp] [WARNING] $Message" -ForegroundColor Yellow }
        "Error"   { Write-Host "[$timestamp] [ERROR] $Message" -ForegroundColor Red }
        "Debug"   { Write-Host "[$timestamp] [DEBUG] $Message" -ForegroundColor Gray }
    }
}

function Get-AwsCliArgs {
    $args = @("--region", $Region, "--output", "json")
    if ($Profile) {
        $args += @("--profile", $Profile)
    }
    return $args
}

function Invoke-AwsCli {
    param(
        [string]$Service,
        [string]$Command,
        [hashtable]$Parameters = @{},
        [switch]$NoOutput
    )
    
    $cliArgs = @($Service, $Command) + (Get-AwsCliArgs)
    
    foreach ($key in $Parameters.Keys) {
        $value = $Parameters[$key]
        if ($value -is [bool]) {
            if ($value) { $cliArgs += "--$key" }
        } elseif ($value -is [hashtable] -or $value -is [array]) {
            $cliArgs += @("--$key", ($value | ConvertTo-Json -Compress -Depth 10))
        } else {
            $cliArgs += @("--$key", $value)
        }
    }
    
    Write-Status "Executing: aws $($cliArgs -join ' ')" -Type Debug
    
    $output = & aws @cliArgs 2>&1
    $exitCode = $LASTEXITCODE
    
    if ($exitCode -ne 0) {
        $errorMsg = $output | Out-String
        throw "AWS CLI command failed (exit code $exitCode): $errorMsg"
    }
    
    if (-not $NoOutput -and $output) {
        $outputStr = $output | Out-String
        return $outputStr | ConvertFrom-Json
    }
    return $null
}

function Get-AccountId {
    $cliArgs = @("sts", "get-caller-identity") + (Get-AwsCliArgs)
    $output = & aws @cliArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to get AWS account ID: $($output | Out-String)"
    }
    $identity = $output | Out-String | ConvertFrom-Json
    return $identity.Account
}
#endregion

#region Lex Bot Specifications (from lex_specs.py)
# Define all bot specs per domain matching infra/config/lex_specs.py

$OFT_BOT_SPECS = @(
    @{
        LogicalName = "OftCcuFaqBot"
        BotId = "OFT_CCU_FAQ_Bot"
        BotNameSuffix = "OFT-CCU-FAQ-Bot"
        Aliases = @(
            @{ Key = "lex_oft_ccu_faq"; ParamSuffix = "lex/oft/ccu/faq/alias"; AliasName = "oft-ccu-faq" }
        )
    },
    @{
        LogicalName = "OftCcuGetReferenceNumber"
        BotId = "OFT_CCU_GetReferenceNumber"
        BotNameSuffix = "OFT-CCU-GetReferenceNumber"
        Aliases = @(
            @{ Key = "lex_oft_ccu_reference_number"; ParamSuffix = "lex/oft/ccu/reference-number/alias"; AliasName = "oft-ccu-reference-number" }
        )
    },
    @{
        LogicalName = "OftCcuLanguageSelection"
        BotId = "OFT_CCU_Language_Selection"
        BotNameSuffix = "OFT-CCU-Language-Selection"
        Aliases = @(
            @{ Key = "lex_oft_ccu_language"; ParamSuffix = "lex/oft/ccu/language/alias"; AliasName = "oft-ccu-language" }
        )
    },
    @{
        LogicalName = "OftCcuMenuSelectionBot"
        BotId = "OFT_CCU_MenuSelectionBot"
        BotNameSuffix = "OFT-CCU-MenuSelection"
        Aliases = @(
            @{ Key = "lex_oft_ccu_menu"; ParamSuffix = "lex/oft/ccu/menu/alias"; AliasName = "oft-ccu-menu" }
        )
    },
    @{
        LogicalName = "CallbackBotCcu"
        BotId = "CallBack-Bot-CCU"
        BotNameSuffix = "CallBack-Bot-CCU"
        Aliases = @(
            @{ Key = "lex_oft_ccu_callback"; ParamSuffix = "lex/oft/ccu/callback/alias"; AliasName = "callback-ccu" }
        )
    },
    @{
        LogicalName = "PostCallSurveyBotCcu"
        BotId = "PostCall-SurveyBot-CCU"
        BotNameSuffix = "PostCall-SurveyBot-CCU"
        Aliases = @(
            @{ Key = "lex_oft_ccu_survey"; ParamSuffix = "lex/oft/ccu/survey/alias"; AliasName = "survey-ccu" }
        )
    },
    @{
        LogicalName = "OftCcuSmsBot"
        BotId = "OFT-CCU-SMS-Bot"
        BotNameSuffix = "OFT-CCU-SMS-Bot"
        Aliases = @(
            @{ Key = "lex_oft_ccu_sms"; ParamSuffix = "lex/oft/ccu/sms/alias"; AliasName = "oft-ccu-sms" }
        )
    },
    @{
        LogicalName = "OftUpropertyMenuSelection"
        BotId = "OFT_Unclaimed_Property_MenuSelection"
        BotNameSuffix = "OFT-UProperty-MenuSelection"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_menu"; ParamSuffix = "lex/oft/uproperty/menu/alias"; AliasName = "oft-uproperty-menu" }
        )
    },
    @{
        LogicalName = "OftUpropertyLettersSubMenu"
        BotId = "OFT_UProperty_LettersSubMenuSelection"
        BotNameSuffix = "OFT-UProperty-LettersSubMenu"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_letters_submenu"; ParamSuffix = "lex/oft/uproperty/letters-submenu/alias"; AliasName = "oft-uproperty-letters" }
        )
    },
    @{
        LogicalName = "OftUpropertyGetLetterId"
        BotId = "OFT_Unclaimed_Property_GetLetterID"
        BotNameSuffix = "OFT-UProperty-GetLetterID"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_getletterid"; ParamSuffix = "lex/oft/uproperty/getletterid/alias"; AliasName = "oft-uproperty-getletterid" }
        )
    },
    @{
        LogicalName = "CallbackBotUproperty"
        BotId = "CallBack-Bot-UProperty"
        BotNameSuffix = "CallBack-Bot-UProperty"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_callback"; ParamSuffix = "lex/oft/uproperty/callback/alias"; AliasName = "callback-uproperty" }
        )
    },
    @{
        LogicalName = "PostCallSurveyBotUproperty"
        BotId = "PostCall-SurveyBot-UProperty"
        BotNameSuffix = "PostCall-SurveyBot-UProperty"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_survey"; ParamSuffix = "lex/oft/uproperty/survey/alias"; AliasName = "survey-uproperty" }
        )
    },
    @{
        LogicalName = "SendSmsBotUproperty"
        BotId = "SendSMS-Bot-UProperty"
        BotNameSuffix = "SendSMS-Bot-UProperty"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_sms"; ParamSuffix = "lex/oft/uproperty/sms/alias"; AliasName = "sms-uproperty" }
        )
    },
    @{
        LogicalName = "OftUproprtySmsConnectAgent"
        BotId = "OFT_Unclaimed_Property_SMS_ConnectAgent"
        BotNameSuffix = "OFT-UProperty-SMS-ConnectAgent"
        Aliases = @(
            @{ Key = "lex_oft_uproperty_sms_agent"; ParamSuffix = "lex/oft/uproperty/sms-agent/alias"; AliasName = "sms-agent-uproperty" }
        )
    }
)

$OFOS_BOT_SPECS = @(
    @{
        LogicalName = "DifsMenuSelectionBot"
        BotId = "DIFS_Menu_Selection_Bot"
        BotNameSuffix = "DIFS-Menu-Selection"
        Aliases = @(
            @{ Key = "lex_ofos_difs_menu"; ParamSuffix = "lex/ofos/difs/menu/alias"; AliasName = "difs-menu" }
        )
    },
    @{
        LogicalName = "DifsFaqBot"
        BotId = "DIFS-FAQ-Bot"
        BotNameSuffix = "DIFS-FAQ-Bot"
        Aliases = @(
            @{ Key = "lex_ofos_difs_faq"; ParamSuffix = "lex/ofos/difs/faq/alias"; AliasName = "difs-faq" }
        )
    },
    @{
        LogicalName = "CallbackBotDifs"
        BotId = "CallBack-Bot-DIFS"
        BotNameSuffix = "CallBack-Bot-DIFS"
        Aliases = @(
            @{ Key = "lex_ofos_difs_callback"; ParamSuffix = "lex/ofos/difs/callback/alias"; AliasName = "callback-difs" }
        )
    },
    @{
        LogicalName = "PostCallSurveyBotDifs"
        BotId = "PostCall-SurveyBot-DIFS"
        BotNameSuffix = "PostCall-SurveyBot-DIFS"
        Aliases = @(
            @{ Key = "lex_ofos_difs_survey"; ParamSuffix = "lex/ofos/difs/survey/alias"; AliasName = "survey-difs" }
        )
    },
    @{
        LogicalName = "SendSmsBotDifs"
        BotId = "SendSMS-Bot-DIFS"
        BotNameSuffix = "SendSMS-Bot-DIFS"
        Aliases = @(
            @{ Key = "lex_ofos_difs_sms"; ParamSuffix = "lex/ofos/difs/sms/alias"; AliasName = "sms-difs" }
        )
    }
)

$OCIO_BOT_SPECS = @(
    @{
        LogicalName = "SdMenuSelectionBot"
        BotId = "OCIO_ServiceDesk_MenuSelection"
        BotNameSuffix = "SD-Menu-Selection"
        Aliases = @(
            @{ Key = "lex_ocio_sd_menu"; ParamSuffix = "lex/ocio/sd/menu/alias"; AliasName = "sd-menu" }
        )
    },
    @{
        LogicalName = "SdFaqBot"
        BotId = "ServiceDesk-FAQ-Bot"
        BotNameSuffix = "ServiceDesk-FAQ-Bot"
        Aliases = @(
            @{ Key = "lex_ocio_sd_faq"; ParamSuffix = "lex/ocio/sd/faq/alias"; AliasName = "sd-faq" }
        )
    },
    @{
        LogicalName = "SdCollectTicketDetails"
        BotId = "ServiceDesk-CollectTicketDetails"
        BotNameSuffix = "ServiceDesk-CollectTicketDetails"
        Aliases = @(
            @{ Key = "lex_ocio_sd_ticket_details"; ParamSuffix = "lex/ocio/sd/ticket-details/alias"; AliasName = "sd-ticket-details" }
        )
    },
    @{
        LogicalName = "SdOtherHelp"
        BotId = "OCIO_ServiceDesk_OtherHelp"
        BotNameSuffix = "SD-OtherHelp"
        Aliases = @(
            @{ Key = "lex_ocio_sd_other_help"; ParamSuffix = "lex/ocio/sd/other-help/alias"; AliasName = "sd-other-help" }
        )
    },
    @{
        LogicalName = "SdTicketNumberStatus"
        BotId = "SDTicketNumberStatus"
        BotNameSuffix = "SD-TicketNumberStatus"
        Aliases = @(
            @{ Key = "lex_ocio_sd_ticket_status"; ParamSuffix = "lex/ocio/sd/ticket-status/alias"; AliasName = "sd-ticket-status" }
        )
    },
    @{
        LogicalName = "CallbackBotSd"
        BotId = "CallBack-Bot-SD"
        BotNameSuffix = "CallBack-Bot-SD"
        Aliases = @(
            @{ Key = "lex_ocio_sd_callback"; ParamSuffix = "lex/ocio/sd/callback/alias"; AliasName = "callback-sd" }
        )
    },
    @{
        LogicalName = "PostCallSurveyBotSd"
        BotId = "PostCall-SurveyBot-SD"
        BotNameSuffix = "PostCall-SurveyBot-SD"
        Aliases = @(
            @{ Key = "lex_ocio_sd_survey"; ParamSuffix = "lex/ocio/sd/survey/alias"; AliasName = "survey-sd" }
        )
    },
    @{
        LogicalName = "SendSmsBotSd"
        BotId = "SendSMS-Bot-SD"
        BotNameSuffix = "SendSMS-Bot-SD"
        Aliases = @(
            @{ Key = "lex_ocio_sd_sms"; ParamSuffix = "lex/ocio/sd/sms/alias"; AliasName = "sms-sd" }
        )
    }
)

function Get-BotSpecsForDomain {
    param([string]$DomainName)
    switch ($DomainName) {
        "oft"  { return $OFT_BOT_SPECS }
        "ofos" { return $OFOS_BOT_SPECS }
        "ocio" { return $OCIO_BOT_SPECS }
        default { throw "Unknown domain: $DomainName" }
    }
}
#endregion

#region Lex Bot Export Discovery
function Find-LexBotExport {
    param(
        [string]$BotId,
        [string]$LexBotsPath
    )
    
    # Search for folders containing this bot ID
    $folders = Get-ChildItem -Path $LexBotsPath -Directory -ErrorAction SilentlyContinue
    
    foreach ($folder in $folders) {
        # Look for the bot subdirectory
        $botDirs = Get-ChildItem -Path $folder.FullName -Directory -ErrorAction SilentlyContinue
        foreach ($botDir in $botDirs) {
            $botJsonPath = Join-Path $botDir.FullName "Bot.json"
            if (Test-Path $botJsonPath) {
                $botJson = Get-Content $botJsonPath -Raw | ConvertFrom-Json
                if ($botJson.name -eq $BotId) {
                    # Found the bot - return export info
                    $locales = @()
                    $localesDir = Join-Path $botDir.FullName "BotLocales"
                    if (Test-Path $localesDir) {
                        $localeDirs = Get-ChildItem -Path $localesDir -Directory -ErrorAction SilentlyContinue
                        foreach ($localeDir in $localeDirs) {
                            $localeJsonPath = Join-Path $localeDir.FullName "BotLocale.json"
                            if (Test-Path $localeJsonPath) {
                                $localeJson = Get-Content $localeJsonPath -Raw | ConvertFrom-Json
                                $locales += $localeJson.identifier
                            } else {
                                $locales += $localeDir.Name
                            }
                        }
                    }
                    if ($locales.Count -eq 0) { $locales = @("en_US") }
                    
                    return @{
                        Path = $folder.FullName
                        BotName = $botJson.name
                        Identifier = $botJson.identifier
                        IdleSessionTtl = if ($botJson.idleSessionTTLInSeconds) { $botJson.idleSessionTTLInSeconds } else { 300 }
                        Locales = $locales
                    }
                }
            }
        }
    }
    
    return $null
}
#endregion

#region Lex Bot Deployment Functions
function Ensure-LexServiceLinkedRole {
    Write-Status "Ensuring Lex V2 service-linked role exists..."
    
    $cliArgs = @("iam", "create-service-linked-role", "--aws-service-name", "lexv2.amazonaws.com") + (Get-AwsCliArgs)
    $output = & aws @cliArgs 2>&1
    $outputStr = $output | Out-String
    
    if ($LASTEXITCODE -eq 0) {
        Write-Status "Created Lex V2 service-linked role" -Type Success
    } elseif ($outputStr -match "already exists" -or $outputStr -match "InvalidInput" -or $outputStr -match "has been taken") {
        Write-Status "Lex V2 service-linked role already exists" -Type Debug
    } else {
        Write-Status "Note: Service-linked role check returned: $outputStr" -Type Warning
    }
    
    # Get account ID for constructing the role ARN
    $cliArgs = @("sts", "get-caller-identity") + (Get-AwsCliArgs)
    $output = & aws @cliArgs 2>&1
    $identity = $output | Out-String | ConvertFrom-Json
    
    return "arn:aws:iam::$($identity.Account):role/aws-service-role/lexv2.amazonaws.com/AWSServiceRoleForLexV2Bots"
}

function Get-ExistingBot {
    param([string]$BotName)
    
    $cliArgs = @("lexv2-models", "list-bots", "--max-results", "100") + (Get-AwsCliArgs)
    $output = & aws @cliArgs 2>&1
    
    if ($LASTEXITCODE -ne 0) {
        Write-Status "Error listing bots: $($output | Out-String)" -Type Warning
        return $null
    }
    
    $result = $output | Out-String | ConvertFrom-Json
    
    foreach ($summary in $result.botSummaries) {
        if ($summary.botName -eq $BotName) {
            return $summary
        }
    }
    
    return $null
}

function Remove-ExistingBot {
    param([string]$BotId)
    
    Write-Status "Deleting existing bot: $BotId"
    
    $cliArgs = @("lexv2-models", "delete-bot", "--bot-id", $BotId, "--skip-resource-in-use-check") + (Get-AwsCliArgs)
    $output = & aws @cliArgs 2>&1
    
    if ($LASTEXITCODE -ne 0) {
        $errorStr = $output | Out-String
        if ($errorStr -notmatch "ResourceNotFoundException") {
            throw "Failed to delete bot: $errorStr"
        }
        Write-Status "Bot already deleted or not found" -Type Debug
        return
    }
    
    # Wait for deletion
    $maxWait = 120
    $waited = 0
    while ($waited -lt $maxWait) {
        Start-Sleep -Seconds 5
        $waited += 5
        
        $cliArgs = @("lexv2-models", "describe-bot", "--bot-id", $BotId) + (Get-AwsCliArgs)
        $output = & aws @cliArgs 2>&1
        
        if ($LASTEXITCODE -ne 0) {
            Write-Status "Bot deleted successfully" -Type Success
            return
        }
        
        Write-Status "Waiting for bot deletion..." -Type Debug
    }
    
    throw "Timeout waiting for bot deletion"
}

function New-LexBotFromExport {
    param(
        [hashtable]$BotSpec,
        [hashtable]$ExportInfo,
        [string]$ServiceLinkedRoleArn,
        [string]$BotName
    )
    
    Write-Status "Creating Lex bot: $BotName from export at $($ExportInfo.Path)"
    
    # Create a zip file of the export
    $tempDir = Join-Path $env:TEMP "lex-deploy-$(Get-Random)"
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    $zipPath = Join-Path $tempDir "$($BotSpec.BotId).zip"
    
    try {
        Write-Status "Creating zip archive..." -Type Debug
        
        # Debug: List contents of export directory
        Write-Status "Export directory contents:" -Type Debug
        Get-ChildItem -Path $ExportInfo.Path -Recurse | ForEach-Object {
            $relativePath = $_.FullName.Substring($ExportInfo.Path.Length + 1)
            Write-Status "  $relativePath" -Type Debug
        }
        
        # Use .NET ZipArchive for precise control over the zip structure
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        Add-Type -AssemblyName System.IO.Compression
        
        if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
        
        # Create zip and add all files maintaining relative paths
        $zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
        try {
            Get-ChildItem -Path $ExportInfo.Path -Recurse -File | ForEach-Object {
                $relativePath = $_.FullName.Substring($ExportInfo.Path.Length + 1).Replace('\', '/')
                Write-Status "  Adding to zip: $relativePath" -Type Debug
                [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $relativePath, [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
            }
        } finally {
            $zip.Dispose()
        }
        
        Write-Status "Zip created at: $zipPath" -Type Debug
        
        # Create upload URL first
        $cliArgs = @(
            "lexv2-models", "create-upload-url"
        ) + (Get-AwsCliArgs)
        
        Write-Status "Creating upload URL..." -Type Debug
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create upload URL: $($output | Out-String)"
        }
        $uploadResult = $output | Out-String | ConvertFrom-Json
        $uploadUrl = $uploadResult.uploadUrl
        $importId = $uploadResult.importId
        
        Write-Status "Upload URL created. Import ID: $importId" -Type Debug
        
        # Upload the file using Invoke-WebRequest
        Write-Status "Uploading bot export zip file..." -Type Debug
        $fileBytes = [System.IO.File]::ReadAllBytes($zipPath)
        try {
            Invoke-WebRequest -Uri $uploadUrl -Method Put -Body $fileBytes -ContentType "application/zip" -UseBasicParsing | Out-Null
        } catch {
            throw "Failed to upload zip file: $_"
        }
        Write-Status "Upload completed" -Type Success
        
        # Start import - write JSON to temp file to avoid PowerShell quote escaping issues
        $importSpec = @{
            botImportSpecification = @{
                botName = $BotName
                roleArn = $ServiceLinkedRoleArn
                dataPrivacy = @{ childDirected = $false }
                idleSessionTTLInSeconds = [int]$ExportInfo.IdleSessionTtl
            }
        }
        $importSpecJson = $importSpec | ConvertTo-Json -Depth 10
        $importSpecFile = Join-Path $tempDir "import-spec.json"
        # Use WriteAllText to avoid UTF-8 BOM that Out-File adds
        [System.IO.File]::WriteAllText($importSpecFile, $importSpecJson)
        
        $cliArgs = @(
            "lexv2-models", "start-import",
            "--import-id", $importId,
            "--resource-specification", "file://$importSpecFile",
            "--merge-strategy", "Overwrite"
        ) + (Get-AwsCliArgs)
        
        Write-Status "Starting import with spec: $($importSpec | ConvertTo-Json -Compress -Depth 10)" -Type Debug
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to start import: $($output | Out-String)"
        }
        $importResult = $output | Out-String | ConvertFrom-Json
        Write-Status "Import started" -Type Success
        
        # Wait for import
        $maxWait = 600
        $waited = 0
        $botId = $null
        
        while ($waited -lt $maxWait) {
            Start-Sleep -Seconds 10
            $waited += 10
            
            $cliArgs = @(
                "lexv2-models", "describe-import",
                "--import-id", $importId
            ) + (Get-AwsCliArgs)
            
            $output = & aws @cliArgs 2>&1
            if ($LASTEXITCODE -ne 0) {
                Write-Status "Warning checking import status: $($output | Out-String)" -Type Warning
                continue
            }
            $status = $output | Out-String | ConvertFrom-Json
            Write-Status "Import status: $($status.importStatus)" -Type Debug
            
            if ($status.importStatus -eq "Completed") {
                $botId = $status.importedResourceId
                Write-Status "Import completed. Bot ID: $botId" -Type Success
                break
            } elseif ($status.importStatus -eq "Failed") {
                $reasons = if ($status.failureReasons) { $status.failureReasons -join ', ' } else { "Unknown" }
                throw "Import failed: $reasons"
            }
        }
        
        if ($waited -ge $maxWait) {
            throw "Timeout waiting for import to complete"
        }
        
        if (-not $botId) {
            throw "Bot ID not returned from import"
        }
        
        return @{
            BotId = $botId
            Locales = $ExportInfo.Locales
        }
        
    } finally {
        # Cleanup temp files
        if (Test-Path $tempDir) {
            Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function New-LexBotFallback {
    param(
        [hashtable]$BotSpec,
        [string]$ServiceLinkedRoleArn,
        [string]$BotName
    )
    
    Write-Status "Creating fallback Lex bot: $BotName (no export found)"
    
    # Create a minimal bot with fallback intents
    $locales = @("en_US")
    
    $cliArgs = @(
        "lexv2-models", "create-bot",
        "--bot-name", $BotName,
        "--role-arn", $ServiceLinkedRoleArn,
        "--data-privacy", '{"childDirected":false}',
        "--idle-session-ttl-in-seconds", "300"
    ) + (Get-AwsCliArgs)
    
    $output = & aws @cliArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create bot: $($output | Out-String)"
    }
    $botResult = $output | Out-String | ConvertFrom-Json
    $botId = $botResult.botId
    
    Write-Status "Bot created with ID: $botId" -Type Success
    
    # Create locale
    foreach ($localeId in $locales) {
        Write-Status "Creating locale: $localeId" -Type Debug
        
        $cliArgs = @(
            "lexv2-models", "create-bot-locale",
            "--bot-id", $botId,
            "--bot-version", "DRAFT",
            "--locale-id", $localeId,
            "--nlu-intent-confidence-threshold", "0.4"
        ) + (Get-AwsCliArgs)
        
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Status "Warning creating locale: $($output | Out-String)" -Type Warning
        }
        
        # Create FallbackIntent
        $cliArgs = @(
            "lexv2-models", "create-intent",
            "--bot-id", $botId,
            "--bot-version", "DRAFT",
            "--locale-id", $localeId,
            "--intent-name", "FallbackIntent",
            "--parent-intent-signature", "AMAZON.FallbackIntent"
        ) + (Get-AwsCliArgs)
        
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Status "Warning creating fallback intent: $($output | Out-String)" -Type Warning
        }
    }
    
    return @{
        BotId = $botId
        Locales = $locales
    }
}

function Build-BotLocales {
    param(
        [string]$BotId,
        [string[]]$Locales
    )
    
    Write-Status "Building bot locales for bot: $BotId"
    
    foreach ($localeId in $Locales) {
        Write-Status "Building locale: $localeId" -Type Debug
        
        $cliArgs = @(
            "lexv2-models", "build-bot-locale",
            "--bot-id", $BotId,
            "--bot-version", "DRAFT",
            "--locale-id", $localeId
        ) + (Get-AwsCliArgs)
        
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Status "Warning building locale $localeId : $($output | Out-String)" -Type Warning
        }
    }
    
    # Wait for all locales to be built
    $maxWait = 600
    $waited = 0
    
    while ($waited -lt $maxWait) {
        Start-Sleep -Seconds 15
        $waited += 15
        
        $allBuilt = $true
        foreach ($localeId in $Locales) {
            $cliArgs = @(
                "lexv2-models", "describe-bot-locale",
                "--bot-id", $BotId,
                "--bot-version", "DRAFT",
                "--locale-id", $localeId
            ) + (Get-AwsCliArgs)
            
            $output = & aws @cliArgs 2>&1
            if ($LASTEXITCODE -ne 0) {
                $errorStr = $output | Out-String
                if ($errorStr -notmatch "ResourceNotFoundException") {
                    Write-Status "Error checking locale $localeId : $errorStr" -Type Warning
                }
                $allBuilt = $false
                continue
            }
            
            $status = $output | Out-String | ConvertFrom-Json
            Write-Status "Locale $localeId status: $($status.botLocaleStatus)" -Type Debug
            
            if ($status.botLocaleStatus -notin @("Built", "ReadyExpressTesting")) {
                if ($status.botLocaleStatus -eq "Failed") {
                    $reasons = if ($status.failureReasons) { $status.failureReasons -join ', ' } else { "Unknown" }
                    throw "Locale $localeId build failed: $reasons"
                }
                $allBuilt = $false
            }
        }
        
        if ($allBuilt) {
            Write-Status "All locales built successfully" -Type Success
            return
        }
    }
    
    throw "Timeout waiting for locale builds"
}

function New-BotVersion {
    param(
        [string]$BotId,
        [string[]]$Locales
    )
    
    Write-Status "Creating bot version for bot: $BotId"
    
    $localeSpecs = @{}
    foreach ($localeId in $Locales) {
        $localeSpecs[$localeId] = @{
            sourceBotVersion = "DRAFT"
        }
    }
    
    # Write JSON to temp file to avoid PowerShell quote escaping issues
    # Use WriteAllText to avoid UTF-8 BOM that Out-File adds
    $tempFile = Join-Path $env:TEMP "lex-locale-spec-$(Get-Random).json"
    $localeSpecJson = $localeSpecs | ConvertTo-Json -Depth 10
    [System.IO.File]::WriteAllText($tempFile, $localeSpecJson)
    
    try {
        $cliArgs = @(
            "lexv2-models", "create-bot-version",
            "--bot-id", $BotId,
            "--bot-version-locale-specification", "file://$tempFile"
        ) + (Get-AwsCliArgs)
        
        Write-Status "Creating version with locale spec for locales: $($Locales -join ', ')" -Type Debug
        
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create bot version: $($output | Out-String)"
        }
        $versionResult = $output | Out-String | ConvertFrom-Json
        $botVersion = $versionResult.botVersion
        
        Write-Status "Bot version created: $botVersion" -Type Success
    } finally {
        Remove-Item -Path $tempFile -Force -ErrorAction SilentlyContinue
    }
    
    # Wait for version to be available
    $maxWait = 300
    $waited = 0
    
    while ($waited -lt $maxWait) {
        Start-Sleep -Seconds 10
        $waited += 10
        
        $cliArgs = @(
            "lexv2-models", "describe-bot-version",
            "--bot-id", $BotId,
            "--bot-version", $botVersion
        ) + (Get-AwsCliArgs)
        
        $output = & aws @cliArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Status "Warning checking version status: $($output | Out-String)" -Type Warning
            continue
        }
        $status = $output | Out-String | ConvertFrom-Json
        Write-Status "Version status: $($status.botStatus)" -Type Debug
        
        if ($status.botStatus -eq "Available") {
            Write-Status "Bot version $botVersion is available" -Type Success
            return $botVersion
        } elseif ($status.botStatus -eq "Failed") {
            $reasons = if ($status.failureReasons) { $status.failureReasons -join ', ' } else { "Unknown" }
            throw "Bot version creation failed: $reasons"
        }
    }
    
    throw "Timeout waiting for bot version to be available"
}

function New-BotAlias {
    param(
        [string]$BotId,
        [string]$BotVersion,
        [string]$AliasName,
        [string[]]$Locales
    )
    
    Write-Status "Creating bot alias: $AliasName for bot $BotId version $BotVersion"
    
    # Check if alias already exists
    $cliArgs = @(
        "lexv2-models", "list-bot-aliases",
        "--bot-id", $BotId
    ) + (Get-AwsCliArgs)
    
    $output = & aws @cliArgs 2>&1
    $existingAlias = $null
    if ($LASTEXITCODE -eq 0) {
        $existingAliases = $output | Out-String | ConvertFrom-Json
        $existingAlias = $existingAliases.botAliasSummaries | Where-Object { $_.botAliasName -eq $AliasName }
    }
    
    $localeSettings = @{}
    foreach ($localeId in $Locales) {
        $localeSettings[$localeId] = @{
            enabled = $true
        }
    }
    
    # Write JSON to temp file to avoid PowerShell quote escaping issues
    # Use WriteAllText to avoid UTF-8 BOM that Out-File adds
    $tempFile = Join-Path $env:TEMP "lex-alias-settings-$(Get-Random).json"
    $localeSettingsJson = $localeSettings | ConvertTo-Json -Depth 10
    [System.IO.File]::WriteAllText($tempFile, $localeSettingsJson)
    
    try {
        if ($existingAlias) {
            Write-Status "Updating existing alias: $AliasName (ID: $($existingAlias.botAliasId))" -Type Debug
            
            $cliArgs = @(
                "lexv2-models", "update-bot-alias",
                "--bot-id", $BotId,
                "--bot-alias-id", $existingAlias.botAliasId,
                "--bot-alias-name", $AliasName,
                "--bot-version", $BotVersion,
                "--bot-alias-locale-settings", "file://$tempFile"
            ) + (Get-AwsCliArgs)
            
            $output = & aws @cliArgs 2>&1
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to update bot alias: $($output | Out-String)"
            }
            $aliasResult = $output | Out-String | ConvertFrom-Json
        } else {
            Write-Status "Creating new alias: $AliasName" -Type Debug
            
            $cliArgs = @(
                "lexv2-models", "create-bot-alias",
                "--bot-id", $BotId,
                "--bot-alias-name", $AliasName,
                "--bot-version", $BotVersion,
                "--bot-alias-locale-settings", "file://$tempFile"
            ) + (Get-AwsCliArgs)
            
            $output = & aws @cliArgs 2>&1
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to create bot alias: $($output | Out-String)"
            }
            $aliasResult = $output | Out-String | ConvertFrom-Json
        }
    } finally {
        Remove-Item -Path $tempFile -Force -ErrorAction SilentlyContinue
    }
    
    $aliasId = $aliasResult.botAliasId
    Write-Status "Bot alias created/updated with ID: $aliasId" -Type Success
    
    return $aliasId
}

function Publish-SsmParameter {
    param(
        [string]$ParameterName,
        [string]$Value,
        [string]$Description = "Lex bot alias ARN"
    )
    
    Write-Status "Publishing SSM parameter: $ParameterName"
    
    $cliArgs = @(
        "ssm", "put-parameter",
        "--name", $ParameterName,
        "--value", $Value,
        "--type", "String",
        "--overwrite",
        "--description", $Description
    ) + (Get-AwsCliArgs)
    
    $output = & aws @cliArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to publish SSM parameter: $($output | Out-String)"
    }
    
    Write-Status "SSM parameter published: $ParameterName = $Value" -Type Success
}
#endregion

#region Main Execution
Write-Status "========================================" -Type Info
Write-Status "Lex Bot Deployment Script" -Type Info
Write-Status "========================================" -Type Info
Write-Status "Project: $Project" -Type Info
Write-Status "Environment: $Environment" -Type Info
Write-Status "Domain: $Domain" -Type Info
Write-Status "Region: $Region" -Type Info
if ($Profile) { Write-Status "Profile: $Profile" -Type Info }
if ($DryRun) { Write-Status "DRY RUN MODE - No changes will be made" -Type Warning }
Write-Status "========================================" -Type Info

# Get AWS account ID
$accountId = Get-AccountId
Write-Status "AWS Account: $accountId" -Type Info

# Determine paths
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
$lexBotsPath = Join-Path $repoRoot "lex_bots"

if (-not (Test-Path $lexBotsPath)) {
    Write-Status "Lex bots directory not found: $lexBotsPath" -Type Error
    exit 1
}

Write-Status "Lex bots directory: $lexBotsPath" -Type Debug

# Ensure service-linked role
$serviceLinkedRoleArn = Ensure-LexServiceLinkedRole

# Get bot specs for domain
$botSpecs = Get-BotSpecsForDomain -DomainName $Domain
Write-Status "Found $($botSpecs.Count) bot specs for domain: $Domain" -Type Info

# Track deployed bots
$deployedBots = @{}
$ssmParams = @{}

foreach ($botSpec in $botSpecs) {
    Write-Status "----------------------------------------" -Type Info
    Write-Status "Processing bot: $($botSpec.LogicalName) ($($botSpec.BotId))" -Type Info
    
    # Generate unique bot name
    $botName = "$($botSpec.BotNameSuffix)-$Project-$Environment"
    # Sanitize: only allow letters, numbers, hyphens, underscores
    $botName = $botName -replace '[^A-Za-z0-9_-]', '-'
    $botName = $botName -replace '-{2,}', '-'
    $botName = $botName.Trim('-')
    if ($botName.Length -gt 50) { $botName = $botName.Substring(0, 50) }
    
    Write-Status "Target bot name: $botName" -Type Debug
    
    if ($DryRun) {
        Write-Status "[DRY RUN] Would deploy bot: $botName" -Type Warning
        foreach ($alias in $botSpec.Aliases) {
            $paramName = "/connect/$Project/$Environment/$($alias.ParamSuffix)"
            Write-Status "[DRY RUN] Would create SSM param: $paramName" -Type Warning
        }
        continue
    }
    
    try {
        # Check for existing bot
        $existingBot = Get-ExistingBot -BotName $botName
        
        if ($existingBot -and -not $Force) {
            Write-Status "Bot already exists: $botName (use -Force to overwrite)" -Type Warning
            $botId = $existingBot.botId
            $locales = @("en_US")  # Default, could query actual locales
            
            # Try to get actual locales
            $cliArgs = @(
                "lexv2-models", "list-bot-locales",
                "--bot-id", $botId,
                "--bot-version", "DRAFT"
            ) + (Get-AwsCliArgs)
            
            $output = & aws @cliArgs 2>&1
            if ($LASTEXITCODE -eq 0) {
                $localeResult = $output | Out-String | ConvertFrom-Json
                if ($localeResult.botLocaleSummaries) {
                    $locales = @($localeResult.botLocaleSummaries | ForEach-Object { $_.localeId })
                }
            } else {
                Write-Status "Could not query locales, using default: en_US" -Type Debug
            }
        } elseif ($existingBot -and $Force) {
            Write-Status "Removing existing bot (Force mode): $botName" -Type Warning
            Remove-ExistingBot -BotId $existingBot.botId
            $existingBot = $null
        }
        
        if (-not $existingBot) {
            # Find export for this bot
            $exportInfo = Find-LexBotExport -BotId $botSpec.BotId -LexBotsPath $lexBotsPath
            
            if ($exportInfo) {
                Write-Status "Found export for bot: $($botSpec.BotId)" -Type Success
                $result = New-LexBotFromExport -BotSpec $botSpec -ExportInfo $exportInfo -ServiceLinkedRoleArn $serviceLinkedRoleArn -BotName $botName
                $botId = $result.BotId
                $locales = $result.Locales
            } else {
                Write-Status "No export found for bot: $($botSpec.BotId), creating fallback" -Type Warning
                $result = New-LexBotFallback -BotSpec $botSpec -ServiceLinkedRoleArn $serviceLinkedRoleArn -BotName $botName
                $botId = $result.BotId
                $locales = $result.Locales
            }
        }
        
        # Build locales
        Build-BotLocales -BotId $botId -Locales $locales
        
        # Create version
        $botVersion = New-BotVersion -BotId $botId -Locales $locales
        
        # Create aliases and SSM parameters
        foreach ($aliasSpec in $botSpec.Aliases) {
            $aliasName = $aliasSpec.AliasName
            # Sanitize alias name
            $aliasName = $aliasName -replace '[^A-Za-z0-9_-]', '-'
            $aliasName = $aliasName -replace '-{2,}', '-'
            $aliasName = $aliasName.Trim('-')
            
            $aliasId = New-BotAlias -BotId $botId -BotVersion $botVersion -AliasName $aliasName -Locales $locales
            
            # Build alias ARN
            $aliasArn = "arn:aws:lex:${Region}:${accountId}:bot-alias/${botId}/${aliasId}"
            
            # Publish SSM parameter
            $paramName = "/connect/$Project/$Environment/$($aliasSpec.ParamSuffix)"
            Publish-SsmParameter -ParameterName $paramName -Value $aliasArn -Description "Lex bot alias ARN for $($botSpec.LogicalName)"
            
            $ssmParams[$aliasSpec.Key] = @{
                ParameterName = $paramName
                Value = $aliasArn
            }
        }
        
        $deployedBots[$botSpec.LogicalName] = @{
            BotId = $botId
            BotVersion = $botVersion
            BotName = $botName
        }
        
        Write-Status "Successfully deployed: $($botSpec.LogicalName)" -Type Success
        
    } catch {
        $errorMessage = $_.Exception.Message
        if (-not $errorMessage) { $errorMessage = $_ | Out-String }
        Write-Status "Failed to deploy bot $($botSpec.LogicalName): $errorMessage" -Type Error
        Write-Status "Error details: $_" -Type Debug
    }
}

Write-Status "========================================" -Type Info
Write-Status "Deployment Summary" -Type Info
Write-Status "========================================" -Type Info
Write-Status "Domain: $Domain" -Type Info
Write-Status "Bots deployed: $($deployedBots.Count)" -Type Info
Write-Status "SSM parameters created: $($ssmParams.Count)" -Type Info

if ($deployedBots.Count -gt 0) {
    Write-Status "" -Type Info
    Write-Status "Deployed Bots:" -Type Info
    foreach ($key in $deployedBots.Keys) {
        $bot = $deployedBots[$key]
        Write-Status "  - $key : $($bot.BotName) (ID: $($bot.BotId), Version: $($bot.BotVersion))" -Type Info
    }
}

if ($ssmParams.Count -gt 0) {
    Write-Status "" -Type Info
    Write-Status "SSM Parameters:" -Type Info
    foreach ($key in $ssmParams.Keys) {
        $param = $ssmParams[$key]
        Write-Status "  - $($param.ParameterName)" -Type Info
    }
}

Write-Status "" -Type Info
Write-Status "Deployment complete!" -Type Success
#endregion

