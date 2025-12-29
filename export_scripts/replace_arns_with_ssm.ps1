#Requires -Version 5.1

<#
.SYNOPSIS
    Replaces ARNs in resource files with SSM parameter references and generates updated resources folder.

.DESCRIPTION
    This script:
    1. Scans all files in scripts/resources recursively
    2. Extracts ARNs for lambdas, dynamodb, bedrock KB, lex bots, connect flows/modules/queues/prompts/hours
    3. Generates SSM parameter paths based on resource types and environment names
    4. Replaces ARNs with SSM dynamic references: {{resolve:ssm:<ssm_path>}}
    5. Creates resources_updated folder with the same structure
    6. Updates arn_ssm_mappings.json with all mappings

.PARAMETER ResourcesPath
    Path to the resources directory (default: scripts/resources)

.PARAMETER OutputPath
    Path to the output directory for updated resources (default: scripts/resources_updated)

.PARAMETER MappingsFile
    Path to the ARN to SSM mappings file (default: scripts/output/arn_ssm_mappings.json)

.PARAMETER DryRun
    If set, shows what would be changed without actually making changes

.EXAMPLE
    .\replace_arns_with_ssm.ps1

.EXAMPLE
    .\replace_arns_with_ssm.ps1 -DryRun
#>

param(
    [string]$ResourcesPath = "scripts\resources",
    [string]$OutputPath = "scripts\resources_updated",
    [string]$MappingsFile = "scripts\output\arn_ssm_mappings.json",
    [switch]$DryRun
)

# Ensure paths exist
if (-not (Test-Path $ResourcesPath)) {
    Write-Error "Resources path does not exist: $ResourcesPath"
    exit 1
}

$OutputDir = Split-Path -Parent $MappingsFile
if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}

# Load existing mappings or create new structure
$mappings = @{
    arn_to_ssm_parameter = @{}
    generated_at = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss.ffffffZ")
    source = "replace_arns_with_ssm.ps1"
}

if (Test-Path $MappingsFile) {
    try {
        $existing = Get-Content $MappingsFile -Raw | ConvertFrom-Json
        if ($existing.arn_to_ssm_parameter) {
            $existingMappings = @{}
            $existing.arn_to_ssm_parameter.PSObject.Properties | ForEach-Object {
                $existingMappings[$_.Name] = $_.Value
            }
            $mappings.arn_to_ssm_parameter = $existingMappings
        }
    } catch {
        Write-Warning "Could not load existing mappings file: $_"
    }
}

# Helper function to extract environment name from Connect instance ARN or path
function Get-EnvironmentName {
    param([string]$Path, [hashtable]$ArnInfo = $null)
    
    # Try to extract from path structure: connect/instances/<env-name>/
    if ($Path -match 'connect[\\/]instances[\\/]([^\\/]+)') {
        return $matches[1]
    }
    
    # For Connect resources, try to find instance directory
    $currentPath = $Path
    while ($currentPath) {
        $parent = Split-Path -Parent $currentPath
        if ($parent -and (Test-Path (Join-Path $parent "manifest.json"))) {
            try {
                $manifest = Get-Content (Join-Path $parent "manifest.json") -Raw | ConvertFrom-Json
                if ($manifest.source.connectInstance.instanceAlias) {
                    return $manifest.source.connectInstance.instanceAlias
                }
            } catch {}
        }
        if ($parent -eq $currentPath) { break }
        $currentPath = $parent
    }
    
    # For Lambda resources, try to infer from directory structure or use a default
    if ($ArnInfo -and $ArnInfo.ResourceType -eq "lambda") {
        # Check if we can find a Connect instance that uses this lambda
        $connectPath = Join-Path $ResourcesPath "connect\instances"
        if (Test-Path $connectPath) {
            foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
                $inventoryPath = Join-Path $instanceDir.FullName "inventory.json"
                if (Test-Path $inventoryPath) {
                    try {
                        $inventory = Get-Content $inventoryPath -Raw | ConvertFrom-Json
                        if ($inventory.lambdas -contains $ArnInfo.ResourceName) {
                            $manifestPath = Join-Path $instanceDir.FullName "manifest.json"
                            if (Test-Path $manifestPath) {
                                $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
                                if ($manifest.source.connectInstance.instanceAlias) {
                                    return $manifest.source.connectInstance.instanceAlias
                                }
                            }
                        }
                    } catch {}
                }
            }
        }
    }
    
    return $null
}

# Helper function to generate SSM path for different resource types
function Get-SsmPath {
    param(
        [string]$Arn,
        [string]$ResourceType,
        [string]$ResourceName,
        [string]$EnvironmentName,
        [string]$AliasId = $null
    )
    
    $basePath = "/connect/$EnvironmentName"
    
    switch ($ResourceType) {
        "lambda" {
            return "$basePath/lambdas/$ResourceName/arn"
        }
        "dynamodb" {
            return "$basePath/dynamodb/$ResourceName/arn"
        }
        "bedrock_kb" {
            return "$basePath/bedrock/knowledge-bases/$ResourceName/arn"
        }
        "lex_bot_alias" {
            if ($AliasId) {
                return "$basePath/lex/$ResourceName/aliases/$AliasId/arn"
            }
            return "$basePath/lex/$ResourceName/aliases/default/arn"
        }
        "connect_flow" {
            return "$basePath/contact_flows/$ResourceName/arn"
        }
        "connect_module" {
            return "$basePath/contact_flow_modules/$ResourceName/arn"
        }
        "connect_queue" {
            return "$basePath/queues/$ResourceName/arn"
        }
        "connect_prompt" {
            return "$basePath/prompts/$ResourceName/arn"
        }
        "connect_hours" {
            return "$basePath/hours_of_operation/$ResourceName/arn"
        }
        default {
            return $null
        }
    }
}

# Helper function to parse ARN and extract resource information
function Parse-Arn {
    param([string]$Arn)
    
    if ($Arn -notmatch '^arn:aws:([^:]+):([^:]*):([^:]*):(.+)$') {
        return $null
    }
    
    $service = $matches[1]
    $region = $matches[2]
    $account = $matches[3]
    $resource = $matches[4]
    
    $result = @{
        Service = $service
        Region = $region
        Account = $account
        Resource = $resource
    }
    
    # Parse resource-specific details
    switch ($service) {
        "lambda" {
            if ($resource -match '^function:(.+)$') {
                $result.ResourceType = "lambda"
                $result.ResourceName = $matches[1]
            }
        }
        "dynamodb" {
            if ($resource -match '^table/(.+)$') {
                $result.ResourceType = "dynamodb"
                $result.ResourceName = $matches[1]
            }
        }
        "bedrock" {
            if ($resource -match '^knowledge-base/(.+)$') {
                $result.ResourceType = "bedrock_kb"
                $result.ResourceName = $matches[1]
            }
        }
        "lex" {
            if ($resource -match '^bot-alias/([^/]+)/(.+)$') {
                $result.ResourceType = "lex_bot_alias"
                $result.BotId = $matches[1]
                $result.AliasId = $matches[2]
            }
        }
        "connect" {
            if ($resource -match '^instance/([^/]+)/(contact-flow|flow-module|queue|prompt|hours-of-operation)/(.+)$') {
                $result.InstanceId = $matches[1]
                $result.ConnectResourceType = $matches[2]
                $result.ResourceId = $matches[3]
                
                switch ($matches[2]) {
                    "contact-flow" { $result.ResourceType = "connect_flow" }
                    "flow-module" { $result.ResourceType = "connect_module" }
                    "queue" { $result.ResourceType = "connect_queue" }
                    "prompt" { $result.ResourceType = "connect_prompt" }
                    "hours-of-operation" { $result.ResourceType = "connect_hours" }
                }
            }
        }
    }
    
    return $result
}

# Function to get resource name from file context
function Get-ResourceNameFromFile {
    param(
        [string]$FilePath,
        [hashtable]$ArnInfo
    )
    
    $fileName = [System.IO.Path]::GetFileNameWithoutExtension($FilePath)
    $dirName = Split-Path -Leaf (Split-Path -Parent $FilePath)
    
    # For Connect resources, try to get logical name from the file or _export_map.json
    if ($ArnInfo.ResourceType -like "connect_*") {
        try {
            $content = Get-Content $FilePath -Raw | ConvertFrom-Json
            if ($content.logicalName) {
                return $content.logicalName
            }
            if ($content.Name) {
                return $content.Name
            }
        } catch {}
        
        # Try to find in _export_map.json
        $instanceDir = Split-Path -Parent (Split-Path -Parent $FilePath)
        $exportMapPath = Join-Path $instanceDir "_export_map.json"
        if (Test-Path $exportMapPath) {
            try {
                $exportMap = Get-Content $exportMapPath -Raw | ConvertFrom-Json
                if ($exportMap.sourceIdToLogicalName) {
                    foreach ($entry in $exportMap.sourceIdToLogicalName.PSObject.Properties) {
                        $entryValue = $entry.Value
                        if ($entryValue.resourceType -eq $ArnInfo.ResourceType.Replace("connect_", "") -and 
                            $entryValue.logicalName) {
                            # Check if this matches our resource ID
                            if ($ArnInfo.ResourceId -eq $entry.Name) {
                                return $entryValue.logicalName
                            }
                        }
                    }
                }
            } catch {}
        }
        
        # Try inventory.json
        $inventoryPath = Join-Path $instanceDir "inventory.json"
        if (Test-Path $inventoryPath) {
            try {
                $inventory = Get-Content $inventoryPath -Raw | ConvertFrom-Json
                $resourceTypeKey = $ArnInfo.ResourceType.Replace("connect_", "")
                if ($resourceTypeKey -eq "flow") { $resourceTypeKey = "flows" }
                if ($resourceTypeKey -eq "module") { $resourceTypeKey = "modules" }
                if ($resourceTypeKey -eq "hours") { $resourceTypeKey = "hours" }
                if ($resourceTypeKey -eq "prompt") { $resourceTypeKey = "prompts" }
                if ($resourceTypeKey -eq "queue") { $resourceTypeKey = "queues" }
                
                if ($inventory.$resourceTypeKey) {
                    foreach ($item in $inventory.$resourceTypeKey) {
                        if ($item.logicalName) {
                            # Try to match by checking if the file name matches
                            if ($fileName -eq $item.logicalName -or $fileName -eq $item.name) {
                                return $item.logicalName
                            }
                        }
                    }
                }
            } catch {}
        }
        
        return $fileName
    }
    
    # For Lex bots, try to get bot name from Bot.json
    if ($ArnInfo.ResourceType -eq "lex_bot_alias") {
        $botDir = Split-Path -Parent (Split-Path -Parent $FilePath)
        $botJsonPath = Join-Path $botDir "expanded\Bot.json"
        if (Test-Path $botJsonPath) {
            try {
                $botJson = Get-Content $botJsonPath -Raw | ConvertFrom-Json
                if ($botJson.name) {
                    return $botJson.name
                }
            } catch {}
        }
        return $dirName
    }
    
    # For Lambda, use directory name
    if ($ArnInfo.ResourceType -eq "lambda") {
        $lambdaDir = Split-Path -Parent $FilePath
        $functionJsonPath = Join-Path $lambdaDir "function.json"
        if (Test-Path $functionJsonPath) {
            try {
                $functionJson = Get-Content $functionJsonPath -Raw | ConvertFrom-Json
                if ($functionJson.functionName) {
                    return $functionJson.functionName
                }
            } catch {}
        }
        return $dirName
    }
    
    # Default to directory name or file name
    return $dirName -or $fileName
}

# Function to find Lex bot name from bot ID
function Get-LexBotNameFromId {
    param([string]$BotId)
    
    $lexBotsPath = Join-Path $ResourcesPath "lexbots"
    if (-not (Test-Path $lexBotsPath)) {
        return $null
    }
    
    foreach ($botDir in Get-ChildItem $lexBotsPath -Directory) {
        $botJsonPath = Join-Path $botDir "expanded\Bot.json"
        if (Test-Path $botJsonPath) {
            try {
                $botJson = Get-Content $botJsonPath -Raw | ConvertFrom-Json
                if ($botJson.identifier -eq $BotId) {
                    return $botJson.name
                }
            } catch {}
        }
    }
    
    return $null
}

# Function to process a file and replace ARNs
function Process-File {
    param(
        [string]$FilePath,
        [string]$OutputFilePath
    )
    
    $content = Get-Content $FilePath -Raw
    $modified = $false
    $arnMatches = [regex]::Matches($content, 'arn:aws:[^"\s}]+')
    
    foreach ($match in $arnMatches) {
        $arn = $match.Value
        $arnInfo = Parse-Arn $arn
        
        if (-not $arnInfo -or -not $arnInfo.ResourceType) {
            continue
        }
        
        # Skip foundation model ARNs (they're AWS managed)
        if ($arn -match 'foundation-model') {
            continue
        }
        
        # Get environment name
        $envName = Get-EnvironmentName -Path $FilePath -ArnInfo $arnInfo
        if (-not $envName) {
            # Try to infer from Connect instance ARN if available
            if ($arnInfo.InstanceId) {
                # Search for instance in manifest files
                $connectPath = Join-Path $ResourcesPath "connect\instances"
                if (Test-Path $connectPath) {
                    foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
                        $manifestPath = Join-Path $instanceDir.FullName "manifest.json"
                        if (Test-Path $manifestPath) {
                            try {
                                $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
                                if ($manifest.source.connectInstance.instanceArn -match $arnInfo.InstanceId) {
                                    $envName = $manifest.source.connectInstance.instanceAlias
                                    break
                                }
                            } catch {}
                        }
                    }
                }
            }
            
            if (-not $envName) {
                Write-Warning "Could not determine environment for ARN: $arn in file: $FilePath"
                continue
            }
        }
        
        # Get resource name
        $resourceName = Get-ResourceNameFromFile $FilePath $arnInfo
        
        # Special handling for Lex bots - need to get bot name from bot ID
        if ($arnInfo.ResourceType -eq "lex_bot_alias" -and $arnInfo.BotId) {
            $botName = Get-LexBotNameFromId $arnInfo.BotId
            if ($botName) {
                $resourceName = $botName
            }
        }
        
        # Generate SSM path
        $ssmPath = Get-SsmPath -Arn $arn -ResourceType $arnInfo.ResourceType `
            -ResourceName $resourceName -EnvironmentName $envName `
            -AliasId $arnInfo.AliasId
        
        if ($ssmPath) {
            # Add to mappings
            if (-not $mappings.arn_to_ssm_parameter.ContainsKey($arn)) {
                $mappings.arn_to_ssm_parameter[$arn] = $ssmPath
            }
            
            # Replace ARN with SSM dynamic reference
            $ssmRef = "{{resolve:ssm:$ssmPath}}"
            $content = $content -replace [regex]::Escape($arn), $ssmRef
            $modified = $true
            
            if ($DryRun) {
                Write-Host "Would replace: $arn -> $ssmRef" -ForegroundColor Yellow
            } else {
                Write-Host "Replaced: $arn -> $ssmRef" -ForegroundColor Green
            }
        }
    }
    
    if ($modified -or -not $DryRun) {
        $outputDir = Split-Path -Parent $OutputFilePath
        if (-not (Test-Path $outputDir)) {
            New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
        }
        
        if (-not $DryRun) {
            Set-Content -Path $OutputFilePath -Value $content -NoNewline
        }
    }
    
    return $modified
}

# Main processing
Write-Host "Starting ARN replacement process..." -ForegroundColor Cyan
Write-Host "Resources Path: $ResourcesPath" -ForegroundColor Cyan
Write-Host "Output Path: $OutputPath" -ForegroundColor Cyan
Write-Host "Mappings File: $MappingsFile" -ForegroundColor Cyan
if ($DryRun) {
    Write-Host "DRY RUN MODE - No files will be modified" -ForegroundColor Yellow
}
Write-Host ""

$filesProcessed = 0
$filesModified = 0

# Process all JSON files in resources directory
$resourceFiles = Get-ChildItem -Path $ResourcesPath -Filter "*.json" -Recurse | Where-Object {
    $_.FullName -notmatch '\\raw\\' -and
    $_.FullName -notmatch '\\node_modules\\' -and
    $_.FullName -notmatch '\\.git\\'
}

foreach ($file in $resourceFiles) {
    $relativePath = $file.FullName.Substring((Resolve-Path $ResourcesPath).Path.Length + 1)
    $outputFile = Join-Path $OutputPath $relativePath
    
    $filesProcessed++
    if (Process-File -FilePath $file.FullName -OutputFilePath $outputFile) {
        $filesModified++
    }
}

# Copy non-JSON files (maintaining structure)
Write-Host ""
Write-Host "Copying non-JSON files..." -ForegroundColor Cyan
$otherFiles = Get-ChildItem -Path $ResourcesPath -Recurse -File | Where-Object {
    $_.Extension -ne ".json" -and
    $_.FullName -notmatch '\\raw\\' -and
    $_.FullName -notmatch '\\node_modules\\' -and
    $_.FullName -notmatch '\\.git\\'
}

foreach ($file in $otherFiles) {
    $relativePath = $file.FullName.Substring((Resolve-Path $ResourcesPath).Path.Length + 1)
    $outputFile = Join-Path $OutputPath $relativePath
    $outputDir = Split-Path -Parent $outputFile
    
    if (-not (Test-Path $outputDir)) {
        New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
    }
    
    if (-not $DryRun) {
        Copy-Item -Path $file.FullName -Destination $outputFile -Force
    }
}

# Save mappings file
if (-not $DryRun) {
    Write-Host ""
    Write-Host "Saving mappings to $MappingsFile..." -ForegroundColor Cyan
    $mappingsJson = $mappings | ConvertTo-Json -Depth 10
    Set-Content -Path $MappingsFile -Value $mappingsJson
}

Write-Host ""
Write-Host "Processing complete!" -ForegroundColor Green
Write-Host "Files processed: $filesProcessed" -ForegroundColor Green
Write-Host "Files modified: $filesModified" -ForegroundColor Green
Write-Host "Total ARN mappings: $($mappings.arn_to_ssm_parameter.Count)" -ForegroundColor Green

