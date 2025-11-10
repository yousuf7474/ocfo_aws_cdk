#Requires -Version 5.1
[CmdletBinding(PositionalBinding = $true)]
param(
    [Parameter(HelpMessage = "AWS regions to target. Defaults to configured region if not provided.")]
    [string[]]$Regions,

    [Parameter(HelpMessage = "AWS named profile to use (falls back to $env:AWS_PROFILE if unset).")]
    [string]$Profile = $env:AWS_PROFILE,

    [Parameter(HelpMessage = "Maximum time (seconds) to wait for deletions.")]
    [int]$MaxWaitSeconds = 900
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($Profile -and $Profile.Trim()) { $env:AWS_PROFILE = $Profile.Trim() }
if (-not $env:AWS_DEFAULT_REGION -and $env:AWS_REGION) { $env:AWS_DEFAULT_REGION = $env:AWS_REGION }
$env:AWS_SDK_LOAD_CONFIG = '1'
function Write-Log {
    param(
        [string]$Message,
        [ValidateSet('INFO','WARN','ERROR','SUCCESS')]
        [string]$Level = 'INFO'
    )
    $timestamp = (Get-Date).ToString('s')
    Write-Host "[$timestamp][$Level] $Message"
}

function Get-ConfiguredRegion {
    try {
        if ($env:AWS_REGION -and $env:AWS_REGION.Trim()) { return $env:AWS_REGION }
        if ($env:AWS_DEFAULT_REGION -and $env:AWS_DEFAULT_REGION.Trim()) { return $env:AWS_DEFAULT_REGION }
        $cfg = (& aws configure get region 2>$null)
        if ($LASTEXITCODE -eq 0 -and $cfg) { return $cfg.Trim() }
    } catch { }
    return $null
}

function Invoke-Aws {
    param(
        [string[]]$Args,
        [string]$Region
    )
    $cmd = @('aws')
    if ($Profile -and $Profile.Trim()) {
        $cmd += @('--profile', $Profile.Trim())
    }
    if ($Region -and $Region.Trim()) {
        $cmd += @('--region', $Region.Trim())
    }
    $cmd += $Args
    # Return stdout+stderr; exit code captured via $LASTEXITCODE by caller if needed
    return & $cmd 2>&1
}

function Get-AllLexBots {
    param(
        [string]$Region
    )
    $all = @()
    $nextToken = $null
    do {
        $args = @('lexv2-models','list-bots','--max-results','200','--output','json')
        if ($nextToken) { $args += @('--next-token', $nextToken) }
        $raw = Invoke-Aws -Args $args -Region $Region
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to list bots in $Region. Details: $raw"
        }
        $json = $raw | ConvertFrom-Json
        if ($json -and $json.botSummaries) {
            $all += $json.botSummaries
        }
        $nextToken = $json.nextToken
    } while ($nextToken)
    return $all
}

function Remove-AllAliasesForBot {
    param(
        [string]$Region,
        [string]$BotId
    )
    $nextToken = $null
    do {
        $args = @('lexv2-models','list-bot-aliases','--bot-id',$BotId,'--max-results','200','--output','json')
        if ($nextToken) { $args += @('--next-token', $nextToken) }
        $raw = Invoke-Aws -Args $args -Region $Region
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to list aliases for bot $BotId in $Region. Details: $raw"
        }
        $json = $raw | ConvertFrom-Json
        if ($json -and $json.botAliasSummaries) {
            foreach ($alias in $json.botAliasSummaries) {
                if (-not $alias.botAliasId) { continue }
                Write-Log "Deleting alias '$($alias.botAliasName)' ($($alias.botAliasId)) for bot $BotId in $Region..." 'INFO'
                $delRaw = Invoke-Aws -Args @('lexv2-models','delete-bot-alias','--bot-id',$BotId,'--bot-alias-id',$alias.botAliasId) -Region $Region
                if ($LASTEXITCODE -ne 0) {
                    throw "Failed to delete alias $($alias.botAliasId) for bot $BotId in $Region. Details: $delRaw"
                }
            }
        }
        $nextToken = $json.nextToken
    } while ($nextToken)
}

function Wait-ForLexBotDeletion {
    param(
        [string]$Region,
        [string]$BotId,
        [int]$TimeoutSeconds
    )
    $interval = 5
    $elapsed = 0
    while ($elapsed -lt $TimeoutSeconds) {
        $raw = Invoke-Aws -Args @('lexv2-models','describe-bot','--bot-id',$BotId,'--output','json') -Region $Region
        if ($LASTEXITCODE -ne 0) {
            # Expecting a NotFound when deletion completes
            if ($raw -match 'ResourceNotFound') {
                Write-Log "Bot $BotId deletion confirmed in $Region." 'SUCCESS'
                return
            }
            # Other transient errors: continue waiting
        } else {
            try {
                $desc = $raw | ConvertFrom-Json
                if ($desc -and $desc.botStatus -and $desc.botStatus -in @('Deleting','Creating','Versioning')) {
                    # Still deleting or transitioning
                } else {
                    # Unexpected state - keep waiting a bit more
                }
            } catch {
                # Non-JSON or transient; continue waiting
            }
        }
        Start-Sleep -Seconds $interval
        $elapsed += $interval
    }
    throw "Timed out waiting for bot $BotId deletion in $Region after $TimeoutSeconds seconds."
}

function Remove-LexBotsInRegion {
    param([string]$Region)
    Write-Log "Scanning Lex V2 bots in region $Region..." 'INFO'
    $bots = Get-AllLexBots -Region $Region
    if (-not $bots -or $bots.Count -eq 0) {
        Write-Log "No Lex V2 bots found in $Region." 'INFO'
        return
    }
    foreach ($bot in $bots) {
        $botId = $bot.botId
        $botName = $bot.botName
        Write-Log "Processing bot '$botName' ($botId) in $Region..." 'INFO'
        Remove-AllAliasesForBot -Region $Region -BotId $botId
        Write-Log "Deleting bot '$botName' ($botId) in $Region..." 'INFO'
        $delRaw = Invoke-Aws -Args @('lexv2-models','delete-bot','--bot-id',$botId,'--skip-resource-in-use-check') -Region $Region
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to delete bot $botName ($botId) in $Region. Details: $delRaw"
        }
        Wait-ForLexBotDeletion -Region $Region -BotId $botId -TimeoutSeconds $MaxWaitSeconds
    }
}

function Remove-LexServiceLinkedRole {
    param(
        [string]$RoleName = 'AWSServiceRoleForLexV2Bots'
    )
    Write-Log "Attempting to delete IAM service-linked role '$RoleName'..." 'INFO'
    $roleCheck = Invoke-Aws -Args @('iam','get-role','--role-name',$RoleName,'--output','json') -Region $null
    if ($LASTEXITCODE -ne 0 -and ($roleCheck -match 'NoSuchEntity')) {
        Write-Log "Role '$RoleName' not found. Nothing to delete." 'SUCCESS'
        return
    }

    $del = Invoke-Aws -Args @('iam','delete-service-linked-role','--role-name',$RoleName,'--output','json') -Region $null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to initiate deletion for '$RoleName'. Details: $del"
    }
    $parsed = $del | ConvertFrom-Json
    $taskId = $parsed.DeletionTaskId
    if (-not $taskId) {
        throw "Could not retrieve DeletionTaskId when deleting '$RoleName'. Raw: $del"
    }
    Write-Log "DeletionTaskId: $taskId. Waiting for role deletion to complete..." 'INFO'

    $interval = 5
    $elapsed = 0
    while ($elapsed -lt $MaxWaitSeconds) {
        $statusRaw = Invoke-Aws -Args @('iam','get-service-linked-role-deletion-status','--deletion-task-id',$taskId,'--output','json') -Region $null
        if ($LASTEXITCODE -ne 0) {
            Write-Log "Transient error while checking deletion status. Retrying..." 'WARN'
        } else {
            try {
                $status = $statusRaw | ConvertFrom-Json
                $state = $status.Status
                if ($state -eq 'SUCCEEDED') {
                    Write-Log "Service-linked role '$RoleName' deletion SUCCEEDED." 'SUCCESS'
                    return
                }
                if ($state -eq 'FAILED') {
                    $reason = $status -and $status.Reason
                    throw "Service-linked role '$RoleName' deletion FAILED. Reason: $reason"
                }
                # Otherwise: IN_PROGRESS
            } catch {
                Write-Log "Non-JSON or unexpected response while checking deletion status. Retrying..." 'WARN'
            }
        }
        Start-Sleep -Seconds $interval
        $elapsed += $interval
    }
    throw "Timed out waiting for service-linked role '$RoleName' deletion after $MaxWaitSeconds seconds."
}

# Main
try {
    if (-not $Regions -or $Regions.Count -eq 0) {
        $computed = Get-ConfiguredRegion
        if (-not $computed) {
            throw "No region provided and no default AWS region configured. Provide -Regions or configure a default region."
        }
        $Regions = @($computed)
        Write-Log "No regions provided; using configured region '$computed'." 'INFO'
    }

    foreach ($r in $Regions) {
        Remove-LexBotsInRegion -Region $r
    }

    # Delete the service-linked role after all bots are gone
    Remove-LexServiceLinkedRole
    Write-Log "Lex cleanup complete." 'SUCCESS'
}
catch {
    Write-Log $_.Exception.Message 'ERROR'
    exit 1
}
exit 0


