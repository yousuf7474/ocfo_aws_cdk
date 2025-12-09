<#
.SYNOPSIS
    Fixes Lex bot export issues for clean import.

.DESCRIPTION
    - Renames intents that conflict with AWS built-in intent names
    - Disables conversation logging that requires CloudWatch permissions
    - Fixes other common import issues

.PARAMETER LexBotsPath
    Path to the lex_bots directory

.PARAMETER DryRun
    Show what would be changed without making changes

.EXAMPLE
    .\fix-lex-intent-conflicts.ps1 -LexBotsPath ".\lex_bots"

.EXAMPLE
    .\fix-lex-intent-conflicts.ps1 -LexBotsPath ".\lex_bots" -DryRun
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$LexBotsPath = ".\lex_bots",

    [Parameter(Mandatory = $false)]
    [switch]$DryRun
)

$ErrorActionPreference = "Continue"

# Intent names that conflict with built-in intents
$ConflictingIntents = @{
    "QNAIntent" = "KBQueryIntent"
    "AMAZON.QnAIntent" = "KBQueryIntent"
}

Write-Host "=============================================" -ForegroundColor Cyan
Write-Host "Lex Bot Export Fixer" -ForegroundColor Cyan
Write-Host "=============================================" -ForegroundColor Cyan
Write-Host "Scanning: $LexBotsPath" -ForegroundColor Gray
Write-Host ""

$fixCount = 0

# =====================================================
# Fix 1: Disable conversation logging in Bot.json files
# =====================================================
Write-Host "Checking for conversation logging settings..." -ForegroundColor Yellow

Get-ChildItem -Path $LexBotsPath -Recurse -Filter "Bot.json" | ForEach-Object {
    $botFile = $_
    try {
        $content = Get-Content $botFile.FullName -Raw
        $bot = $content | ConvertFrom-Json
        
        $needsFix = $false
        
        # Check for errorLogSettings
        if ($bot.errorLogSettings -and $bot.errorLogSettings.enabled -eq $true) {
            Write-Host "  Found errorLogSettings.enabled=true in: $($botFile.FullName)" -ForegroundColor Yellow
            $needsFix = $true
        }
        
        # Check for conversationLogSettings
        if ($bot.conversationLogSettings) {
            Write-Host "  Found conversationLogSettings in: $($botFile.FullName)" -ForegroundColor Yellow
            $needsFix = $true
        }
        
        if ($needsFix) {
            if (-not $DryRun) {
                # Disable logging settings
                $bot.errorLogSettings = @{ enabled = $false }
                if ($bot.PSObject.Properties['conversationLogSettings']) {
                    $bot.PSObject.Properties.Remove('conversationLogSettings')
                }
                
                $newContent = $bot | ConvertTo-Json -Depth 20 -Compress
                [System.IO.File]::WriteAllText($botFile.FullName, $newContent)
                Write-Host "    Fixed logging settings!" -ForegroundColor Green
            } else {
                Write-Host "    [DRY RUN] Would disable logging" -ForegroundColor Magenta
            }
            $fixCount++
        }
    } catch {
        Write-Host "  Error processing $($botFile.FullName): $_" -ForegroundColor Red
    }
}

Write-Host ""

# =====================================================
# Fix 2: Intent naming conflicts
# =====================================================
Write-Host "Checking for intent naming conflicts..." -ForegroundColor Yellow

Get-ChildItem -Path $LexBotsPath -Recurse -Filter "Intent.json" | ForEach-Object {
    $intentFile = $_
    try {
        $content = Get-Content $intentFile.FullName -Raw
        $intent = $content | ConvertFrom-Json
        
        if ($ConflictingIntents.ContainsKey($intent.name)) {
            $oldName = $intent.name
            $newName = $ConflictingIntents[$oldName]
            
            Write-Host "  Found conflict: $oldName -> $newName" -ForegroundColor Yellow
            Write-Host "    File: $($intentFile.FullName)" -ForegroundColor Gray
            
            if (-not $DryRun) {
                # Replace the intent name in the JSON
                $newContent = $content -replace "`"name`":\s*`"$oldName`"", "`"name`": `"$newName`""
                
                # Also update any references to the intent name
                $newContent = $newContent -replace "`"$oldName`"", "`"$newName`""
                
                [System.IO.File]::WriteAllText($intentFile.FullName, $newContent)
                Write-Host "    Fixed!" -ForegroundColor Green
            } else {
                Write-Host "    [DRY RUN] Would fix" -ForegroundColor Magenta
            }
            
            $fixCount++
        }
    } catch {
        Write-Host "  Error processing $($intentFile.FullName): $_" -ForegroundColor Red
    }
}

# Also check and fix folder names if they match intent names
Get-ChildItem -Path $LexBotsPath -Recurse -Directory | Where-Object { $ConflictingIntents.ContainsKey($_.Name) } | ForEach-Object {
    $oldDir = $_
    $newName = $ConflictingIntents[$oldDir.Name]
    $newPath = Join-Path $oldDir.Parent.FullName $newName
    
    Write-Host "  Found conflicting folder: $($oldDir.Name) -> $newName" -ForegroundColor Yellow
    Write-Host "    Path: $($oldDir.FullName)" -ForegroundColor Gray
    
    if (-not $DryRun) {
        if (-not (Test-Path $newPath)) {
            Rename-Item -Path $oldDir.FullName -NewName $newName
            Write-Host "    Renamed folder!" -ForegroundColor Green
        } else {
            Write-Host "    Target folder already exists, skipping" -ForegroundColor Yellow
        }
    } else {
        Write-Host "    [DRY RUN] Would rename folder" -ForegroundColor Magenta
    }
    
    $fixCount++
}

Write-Host ""
Write-Host "=============================================" -ForegroundColor Cyan
if ($fixCount -eq 0) {
    Write-Host "No issues found!" -ForegroundColor Green
} else {
    if ($DryRun) {
        Write-Host "Found $fixCount issues. Run without -DryRun to fix them." -ForegroundColor Yellow
    } else {
        Write-Host "Fixed $fixCount issues." -ForegroundColor Green
    }
}
Write-Host "=============================================" -ForegroundColor Cyan

