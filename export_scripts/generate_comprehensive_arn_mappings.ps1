#Requires -Version 5.1

<#
.SYNOPSIS
    Generates comprehensive ARN to SSM parameter mappings for all resource types.

.DESCRIPTION
    This script scans all resources and extracts ARNs for:
    - Lambda functions
    - DynamoDB tables
    - Bedrock Knowledge Bases
    - Lex bot aliases
    - Connect contact flows
    - Connect flow modules
    - Connect queues
    - Connect prompts
    - Connect hours of operation
    
    It generates SSM parameter paths and updates arn_ssm_mappings.json with all mappings.

.PARAMETER ResourcesPath
    Path to the resources directory (default: scripts/resources)

.PARAMETER MappingsFile
    Path to the ARN to SSM mappings file (default: scripts/output/arn_ssm_mappings.json)

.PARAMETER AccountIdFilter
    Only process ARNs from this AWS account ID (default: 647132523552)

.EXAMPLE
    .\generate_comprehensive_arn_mappings.ps1
#>

param(
    [string]$ResourcesPath = "scripts\resources",
    [string]$MappingsFile = "scripts\output\arn_ssm_mappings.json",
    [string]$AccountIdFilter = "647132523552",
    [switch]$Fresh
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

# Load existing mappings (unless -Fresh) or create new structure
$mappings = @{
    arn_to_ssm_parameter = @{}
    generated_at = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss.ffffffZ")
    source = "generate_comprehensive_arn_mappings.ps1"
}

if (-not $Fresh -and (Test-Path $MappingsFile)) {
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

# Helper function to slugify names for SSM paths
function Get-SlugifiedName {
    param([string]$Name)
    
    if ([string]::IsNullOrWhiteSpace($Name)) {
        return "unnamed"
    }
    
    # Replace spaces with underscores, remove special characters
    $slug = $Name.Trim() -replace '\s+', '_' -replace '[^A-Za-z0-9_./-]', '_'
    if ([string]::IsNullOrWhiteSpace($slug)) { return "unnamed" }
    return $slug
}

# Helper: first non-empty string (PowerShell 5.1 safe coalesce)
function Get-FirstNonEmpty {
    param([Parameter(ValueFromRemainingArguments = $true)] $Values)

    foreach ($v in $Values) {
        if ($null -eq $v) { continue }
        $s = [string]$v
        if (-not [string]::IsNullOrWhiteSpace($s)) { return $s }
    }
    return $null
}

# Helper function to extract environment name from Connect instance path
function Get-EnvironmentNameFromPath {
    param([string]$Path)
    
    if ($Path -match 'connect[\\/]instances[\\/]([^\\/]+)') {
        return $matches[1]
    }
    
    # Try to find manifest.json in parent directories
    $currentPath = $Path
    for ($i = 0; $i -lt 10; $i++) {
        $parent = Split-Path -Parent $currentPath
        if (-not $parent -or $parent -eq $currentPath) { break }
        
        $manifestPath = Join-Path $parent "manifest.json"
        if (Test-Path $manifestPath) {
            try {
                $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
                if ($manifest.source.connectInstance.instanceAlias) {
                    return $manifest.source.connectInstance.instanceAlias
                }
            } catch {}
        }
        $currentPath = $parent
    }
    
    return $null
}

# Function to add mapping (avoid duplicates)
function Add-ArnMapping {
    param(
        [string]$Arn,
        [string]$SsmPath
    )
    
    if (-not $Arn -or -not $SsmPath) { return }

    $existing = $mappings.arn_to_ssm_parameter[$Arn]
    $isBadExisting = $false
    if ($existing) {
        # Heuristics for previously-buggy entries
        if ($existing -match '/True(/|$)' -or $existing -match '/unnamed(/|$)' -or $existing -match '/aliases//arn$') {
            $isBadExisting = $true
        }
    }

    if (-not $existing -or $Fresh -or $isBadExisting) {
        $mappings.arn_to_ssm_parameter[$Arn] = $SsmPath
        Write-Host "Mapped: $Arn -> $SsmPath" -ForegroundColor Green
    }
}

# Build a lookup of exported Lambda FunctionName -> FunctionArn from resources/lambdas/*/get-function.json
function Get-LambdaArnLookup {
    param([string]$ResourcesPath)

    $lookup = @{}
    $lambdaRoot = Join-Path $ResourcesPath "lambdas"
    if (-not (Test-Path $lambdaRoot)) { return $lookup }

    Get-ChildItem $lambdaRoot -Directory | ForEach-Object {
        $getFn = Join-Path $_.FullName "get-function.json"
        if (-not (Test-Path $getFn)) { return }
        try {
            $resp = Get-Content $getFn -Raw | ConvertFrom-Json
            $cfg = $resp.Configuration
            if ($cfg -and $cfg.FunctionName -and $cfg.FunctionArn) {
                $lookup[$cfg.FunctionName] = $cfg.FunctionArn
            }
        } catch {}
    }
    return $lookup
}

# Returns $true if candidate looks like a real ARN (and not a JSON-scrape artifact)
function Test-IsValidArn {
    param([string]$Arn)
    if ([string]::IsNullOrWhiteSpace($Arn)) { return $false }
    if ($Arn -match '[\s\\\"]') { return $false } # whitespace, backslash, quote
    return ($Arn -match '^arn:aws:[a-z0-9-]+:[a-z0-9-]*:\d{0,12}:.+$')
}

# Create lambda lookup once
$lambdaArnByName = Get-LambdaArnLookup -ResourcesPath $ResourcesPath

# Process Connect instances
Write-Host "Processing Connect instances..." -ForegroundColor Cyan
$connectPath = Join-Path $ResourcesPath "connect\instances"
if (Test-Path $connectPath) {
    foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
        $envName = $instanceDir.Name
        Write-Host "  Processing environment: $envName" -ForegroundColor Yellow
        
        $manifestPath = Join-Path $instanceDir.FullName "manifest.json"
        $inventoryPath = Join-Path $instanceDir.FullName "inventory.json"
        $exportMapPath = Join-Path $instanceDir.FullName "_export_map.json"
        
        # Also scan raw exports for ARNs
        $rawPath = Join-Path $instanceDir.FullName "raw"
        
        # Load export map for logical name lookups
        $exportMap = @{}
        if (Test-Path $exportMapPath) {
            try {
                $exportMapData = Get-Content $exportMapPath -Raw | ConvertFrom-Json
                if ($exportMapData.sourceIdToLogicalName) {
                    $exportMapData.sourceIdToLogicalName.PSObject.Properties | ForEach-Object {
                        $entry = $_.Value
                        $exportMap[$_.Name] = $entry.logicalName
                    }
                }
            } catch {}
        }
        
        # Process flows
        $flowsPath = Join-Path $instanceDir.FullName "flows"
        if (Test-Path $flowsPath) {
            foreach ($flowFile in Get-ChildItem $flowsPath -Filter "*.json") {
                try {
                    $flow = Get-Content $flowFile.FullName -Raw | ConvertFrom-Json
                    $logicalName = Get-FirstNonEmpty $flow.logicalName $flow.Name ([System.IO.Path]::GetFileNameWithoutExtension($flowFile.Name))
                    
                    # Map Lambda ARNs for any dependencies.lambdas entries (if we have exported get-function.json)
                    $deps = $flow.dependencies
                    if ($deps -and $deps.lambdas) {
                        foreach ($fnName in $deps.lambdas) {
                            if (-not [string]::IsNullOrWhiteSpace([string]$fnName) -and $lambdaArnByName.ContainsKey([string]$fnName)) {
                                $fnArn = $lambdaArnByName[[string]$fnName]
                                if (Test-IsValidArn $fnArn) {
                                    $ssmPath = "/connect/$envName/lambdas/$(Get-SlugifiedName ([string]$fnName))/arn"
                                    Add-ArnMapping -Arn $fnArn -SsmPath $ssmPath
                                }
                            }
                        }
                    }
                    
                    # Extract ARNs from flow content
                    $content = $flow.content
                    if ($content) {
                        if ($content -is [string]) {
                            $contentObj = $content | ConvertFrom-Json
                        } else {
                            $contentObj = $content
                        }
                        $contentJson = $contentObj | ConvertTo-Json -Depth 20
                        
                        # Find Connect flow ARNs in content
                        $arnMatches = [regex]::Matches($contentJson, 'arn:aws:connect:[^"\s}]+')
                        foreach ($match in $arnMatches) {
                            $arn = $match.Value
                            if (-not (Test-IsValidArn $arn)) { continue }
                            if ($arn -match "/contact-flow/([a-f0-9-]+)$") {
                                $flowId = $matches[1]
                                $flowLogicalName = $exportMap[$flowId]
                                if (-not $flowLogicalName) {
                                    $flowLogicalName = $logicalName
                                }
                                $ssmPath = "/connect/$envName/contact_flows/$(Get-SlugifiedName $flowLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/flow-module/([a-f0-9-]+)$") {
                                $moduleId = $matches[1]
                                $moduleLogicalName = $exportMap[$moduleId]
                                if (-not $moduleLogicalName) {
                                    $moduleLogicalName = "module-$moduleId"
                                }
                                $ssmPath = "/connect/$envName/contact_flow_modules/$(Get-SlugifiedName $moduleLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/queue/([a-f0-9-]+)$") {
                                $queueId = $matches[1]
                                $queueLogicalName = $exportMap[$queueId]
                                if (-not $queueLogicalName) {
                                    $queueLogicalName = "queue-$queueId"
                                }
                                $ssmPath = "/connect/$envName/queues/$(Get-SlugifiedName $queueLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/prompt/([a-f0-9-]+)$") {
                                $promptId = $matches[1]
                                $promptLogicalName = $exportMap[$promptId]
                                if (-not $promptLogicalName) {
                                    $promptLogicalName = "prompt-$promptId"
                                }
                                $ssmPath = "/connect/$envName/prompts/$(Get-SlugifiedName $promptLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/hours-of-operation/([a-f0-9-]+)$") {
                                $hooId = $matches[1]
                                $hooLogicalName = $exportMap[$hooId]
                                if (-not $hooLogicalName) {
                                    $hooLogicalName = "hours-$hooId"
                                }
                                $ssmPath = "/connect/$envName/hours_of_operation/$(Get-SlugifiedName $hooLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            }
                        }
                        
                        # Find Lex bot alias ARNs
                        $lexMatches = [regex]::Matches($contentJson, 'arn:aws:lex:[^"\s}]+:bot-alias/([^/]+)/([^"\s}]+)')
                        foreach ($match in $lexMatches) {
                            $arn = $match.Value
                            if (-not (Test-IsValidArn $arn)) { continue }
                            $botId = $match.Groups[1].Value
                            $aliasId = $match.Groups[2].Value
                            
                            # Look up bot name from lexbots directory
                            $botName = $null
                            $lexBotsPath = Join-Path $ResourcesPath "lexbots"
                            if (Test-Path $lexBotsPath) {
                                foreach ($botDir in Get-ChildItem $lexBotsPath -Directory) {
                                    $botJsonPath = Join-Path $botDir.FullName "expanded\Bot.json"
                                    if (Test-Path $botJsonPath) {
                                        try {
                                            $botJson = Get-Content $botJsonPath -Raw | ConvertFrom-Json
                                            if ($botJson.identifier -eq $botId) {
                                                $botName = $botJson.name
                                                break
                                            }
                                        } catch {}
                                    }
                                }
                            }
                            
                            if (-not $botName) {
                                $botName = "lex-bot-$botId"
                            }
                            
                            if ([string]::IsNullOrWhiteSpace($aliasId)) { $aliasId = "default" }
                            $ssmPath = "/connect/$envName/lex/$(Get-SlugifiedName $botName)/aliases/$(Get-SlugifiedName $aliasId)/arn"
                            Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                        }
                        
                        # Find Lambda ARNs
                        $lambdaMatches = [regex]::Matches($contentJson, 'arn:aws:lambda:[^"\s}]+:function:([^"\s}:]+)')
                        foreach ($match in $lambdaMatches) {
                            $arn = $match.Value
                            if (-not (Test-IsValidArn $arn)) { continue }
                            $accountPattern = ':' + $AccountIdFilter + ':'
                            if ($arn -match $accountPattern) {
                                $functionName = $match.Groups[1].Value
                                $ssmPath = "/connect/$envName/lambdas/$(Get-SlugifiedName $functionName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            }
                        }
                        
                        # Find Bedrock KB ARNs
                        $bedrockMatches = [regex]::Matches($contentJson, 'arn:aws:bedrock:[^"\s}]+:knowledge-base/([^"\s}]+)')
                        foreach ($match in $bedrockMatches) {
                            $arn = $match.Value
                            if (-not (Test-IsValidArn $arn)) { continue }
                            $accountPattern = ':' + $AccountIdFilter + ':'
                            if ($arn -match $accountPattern) {
                                $kbId = $match.Groups[1].Value
                                $ssmPath = "/connect/$envName/bedrock/knowledge-bases/$kbId/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            }
                        }
                    }
                } catch {
                    Write-Warning "Error processing flow file $($flowFile.Name): $_"
                }
            }
        }
        
        # Process modules
        $modulesPath = Join-Path $instanceDir.FullName "modules"
        if (Test-Path $modulesPath) {
            foreach ($moduleFile in Get-ChildItem $modulesPath -Filter "*.json") {
                try {
                    $module = Get-Content $moduleFile.FullName -Raw | ConvertFrom-Json
                    $logicalName = Get-FirstNonEmpty $module.logicalName $module.Name ([System.IO.Path]::GetFileNameWithoutExtension($moduleFile.Name))
                    
                    # Map Lambda ARNs for any dependencies.lambdas entries
                    $deps = $module.dependencies
                    if ($deps -and $deps.lambdas) {
                        foreach ($fnName in $deps.lambdas) {
                            if (-not [string]::IsNullOrWhiteSpace([string]$fnName) -and $lambdaArnByName.ContainsKey([string]$fnName)) {
                                $fnArn = $lambdaArnByName[[string]$fnName]
                                if (Test-IsValidArn $fnArn) {
                                    $ssmPath = "/connect/$envName/lambdas/$(Get-SlugifiedName ([string]$fnName))/arn"
                                    Add-ArnMapping -Arn $fnArn -SsmPath $ssmPath
                                }
                            }
                        }
                    }
                    
                    # Similar ARN extraction as flows
                    $content = $module.content
                    if ($content) {
                        if ($content -is [string]) {
                            $contentObj = $content | ConvertFrom-Json
                        } else {
                            $contentObj = $content
                        }
                        $contentJson = $contentObj | ConvertTo-Json -Depth 20
                        
                        # Extract ARNs (same logic as flows)
                        $arnMatches = [regex]::Matches($contentJson, 'arn:aws:(connect|lex|lambda|bedrock):[^"\s}]+')
                        foreach ($match in $arnMatches) {
                            $arn = $match.Value
                            if (-not (Test-IsValidArn $arn)) { continue }
                            # Process similar to flows above
                            if ($arn -match "/flow-module/([a-f0-9-]+)$") {
                                $moduleId = $matches[1]
                                $moduleLogicalName = $exportMap[$moduleId]
                                if (-not $moduleLogicalName) {
                                    $moduleLogicalName = $logicalName
                                }
                                $ssmPath = "/connect/$envName/contact_flow_modules/$(Get-SlugifiedName $moduleLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            }
                        }
                    }
                } catch {
                    Write-Warning "Error processing module file $($moduleFile.Name): $_"
                }
            }
        }
        
        # Process queues
        $queuesPath = Join-Path $instanceDir.FullName "queues"
        if (Test-Path $queuesPath) {
            foreach ($queueFile in Get-ChildItem $queuesPath -Filter "*.json") {
                try {
                    $queue = Get-Content $queueFile.FullName -Raw | ConvertFrom-Json
                    $logicalName = Get-FirstNonEmpty $queue.logicalName $queue.Name ([System.IO.Path]::GetFileNameWithoutExtension($queueFile.Name))
                    
                    # Queue ARNs might be in raw exports or inventory
                    # For now, we'll rely on ARNs found in flow content
                } catch {}
            }
        }
        
        # Process prompts
        $promptsPath = Join-Path $instanceDir.FullName "prompts"
        if (Test-Path $promptsPath) {
            foreach ($promptFile in Get-ChildItem $promptsPath -Filter "*.json") {
                try {
                    $prompt = Get-Content $promptFile.FullName -Raw | ConvertFrom-Json
                    $logicalName = Get-FirstNonEmpty $prompt.logicalName $prompt.Name ([System.IO.Path]::GetFileNameWithoutExtension($promptFile.Name))
                    
                    # Prompt ARNs might be in raw exports
                } catch {}
            }
        }
        
        # Process hours of operation
        $hoursPath = Join-Path $instanceDir.FullName "hours_of_operation"
        if (Test-Path $hoursPath) {
            foreach ($hourFile in Get-ChildItem $hoursPath -Filter "*.json") {
                try {
                    $hours = Get-Content $hourFile.FullName -Raw | ConvertFrom-Json
                    $logicalName = Get-FirstNonEmpty $hours.logicalName $hours.Name ([System.IO.Path]::GetFileNameWithoutExtension($hourFile.Name))
                    
                    # Hours ARNs might be in raw exports
                } catch {}
            }
        }
        
        # Process raw exports for ARNs
        if (Test-Path $rawPath) {
            Write-Host "    Scanning raw exports..." -ForegroundColor Gray
            $rawJsonFiles = Get-ChildItem $rawPath -Filter "*.json" -Recurse
            foreach ($rawFile in $rawJsonFiles) {
                try {
                    $rawContent = Get-Content $rawFile.FullName -Raw
                    $rawObj = $rawContent | ConvertFrom-Json
                    $rawJson = $rawObj | ConvertTo-Json -Depth 20
                    
                    # Extract all ARNs from raw files
                    $arnMatches = [regex]::Matches($rawJson, 'arn:aws:(connect|lex|lambda|bedrock|dynamodb):[^"\s}]+')
                    foreach ($match in $arnMatches) {
                        $arn = $match.Value
                        if (-not (Test-IsValidArn $arn)) { continue }
                        $accountPattern = ':' + $AccountIdFilter + ':'
                        if ($arn -match $accountPattern) {
                            # Process Connect ARNs
                            if ($arn -match "/contact-flow/([a-f0-9-]+)$") {
                                $flowId = $matches[1]
                                $flowLogicalName = $exportMap[$flowId]
                                if (-not $flowLogicalName) {
                                    # Try to get from filename
                                    $fileName = [System.IO.Path]::GetFileNameWithoutExtension($rawFile.Name)
                                    if ($fileName -match '_(.+)$') {
                                        $flowLogicalName = $fileName -replace '_.+$', ''
                                    } else {
                                        $flowLogicalName = "flow-$flowId"
                                    }
                                }
                                $ssmPath = "/connect/$envName/contact_flows/$(Get-SlugifiedName $flowLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/flow-module/([a-f0-9-]+)$") {
                                $moduleId = $matches[1]
                                $moduleLogicalName = $exportMap[$moduleId]
                                if (-not $moduleLogicalName) {
                                    $fileName = [System.IO.Path]::GetFileNameWithoutExtension($rawFile.Name)
                                    if ($fileName -match '_(.+)$') {
                                        $moduleLogicalName = $fileName -replace '_.+$', ''
                                    } else {
                                        $moduleLogicalName = "module-$moduleId"
                                    }
                                }
                                $ssmPath = "/connect/$envName/contact_flow_modules/$(Get-SlugifiedName $moduleLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/queue/([a-f0-9-]+)$") {
                                $queueId = $matches[1]
                                $queueLogicalName = $exportMap[$queueId]
                                if (-not $queueLogicalName) {
                                    $queueLogicalName = "queue-$queueId"
                                }
                                $ssmPath = "/connect/$envName/queues/$(Get-SlugifiedName $queueLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/prompt/([a-f0-9-]+)$") {
                                $promptId = $matches[1]
                                $promptLogicalName = $exportMap[$promptId]
                                if (-not $promptLogicalName) {
                                    $promptLogicalName = "prompt-$promptId"
                                }
                                $ssmPath = "/connect/$envName/prompts/$(Get-SlugifiedName $promptLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            } elseif ($arn -match "/hours-of-operation/([a-f0-9-]+)$") {
                                $hooId = $matches[1]
                                $hooLogicalName = $exportMap[$hooId]
                                if (-not $hooLogicalName) {
                                    $hooLogicalName = "hours-$hooId"
                                }
                                $ssmPath = "/connect/$envName/hours_of_operation/$(Get-SlugifiedName $hooLogicalName)/arn"
                                Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                            }
                        }
                    }
                } catch {
                    Write-Warning "Error processing raw file $($rawFile.Name): $_"
                }
            }
        }
        
        # Process inventory.json for Lex bot references
        if (Test-Path $inventoryPath) {
            try {
                $inventory = Get-Content $inventoryPath -Raw | ConvertFrom-Json
                
                # Process Lex bot alias ARNs from inventory
                if ($inventory.lex.referenceIndex.bySourceAliasArn) {
                    $inventory.lex.referenceIndex.bySourceAliasArn.PSObject.Properties | ForEach-Object {
                        $aliasArn = $_.Name
                        $botInfo = $_.Value
                        $botName = Get-FirstNonEmpty $botInfo.logicalName $botInfo.bot_name
                        $aliasId = Get-FirstNonEmpty $botInfo.aliasId $botInfo.alias_id "default"
                        
                        if ($botName) {
                            $ssmPath = "/connect/$envName/lex/$(Get-SlugifiedName $botName)/aliases/$aliasId/arn"
                            Add-ArnMapping -Arn $aliasArn -SsmPath $ssmPath
                        }
                    }
                }
            } catch {
                Write-Warning "Error processing inventory.json: $_"
            }
        }
    }
}

# Process Lambda functions
Write-Host "Processing Lambda functions..." -ForegroundColor Cyan
$lambdasPath = Join-Path $ResourcesPath "lambdas"
if (Test-Path $lambdasPath) {
    foreach ($lambdaDir in Get-ChildItem $lambdasPath -Directory) {
        $functionJsonPath = Join-Path $lambdaDir.FullName "function.json"
        if (Test-Path $functionJsonPath) {
            try {
                $functionJson = Get-Content $functionJsonPath -Raw | ConvertFrom-Json
                $functionName = Get-FirstNonEmpty $functionJson.functionName $lambdaDir.Name
                
                # Lambda ARNs are typically constructed, but we need to find where they're used
                # Check inventory files for lambda references
                $connectPath = Join-Path $ResourcesPath "connect\instances"
                if (Test-Path $connectPath) {
                    foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
                        $envName = $instanceDir.Name
                        $inventoryPath = Join-Path $instanceDir.FullName "inventory.json"
                        if (Test-Path $inventoryPath) {
                            try {
                                $inventory = Get-Content $inventoryPath -Raw | ConvertFrom-Json
                                if ($inventory.lambdas -contains $functionName) {
                                    # Construct Lambda ARN (we don't have the actual ARN, so we'll need to find it in flow content)
                                    # This will be handled by the flow content scanning above
                                }
                            } catch {}
                        }
                    }
                }
            } catch {}
        }
    }
}

# Process DynamoDB tables
Write-Host "Processing DynamoDB tables..." -ForegroundColor Cyan
$dynamodbExportsPath = Join-Path (Split-Path $ResourcesPath -Parent) "dynamodb_exports"
if (-not (Test-Path $dynamodbExportsPath)) {
    $dynamodbExportsPath = "scripts\dynamodb_exports"
}
if (Test-Path $dynamodbExportsPath) {
    foreach ($ddbFile in Get-ChildItem $dynamodbExportsPath -Filter "*.json") {
        try {
            $ddbExport = Get-Content $ddbFile.FullName -Raw | ConvertFrom-Json
            $tableDesc = $ddbExport.TableDescription
            if ($tableDesc) {
                $tableName = $tableDesc.TableName
                $tableArn = $tableDesc.TableArn
                
                if ($tableArn -and $tableName) {
                    # Extract environment from filename (e.g., oft-aws-test-faq-content.json -> oft-aws-test)
                    $envName = $null
                    if ($ddbFile.Name -match '^([^-]+-[^-]+-[^-]+)-') {
                        $envName = $matches[1]
                    } else {
                        # Try to infer from Connect instances
                        $connectPath = Join-Path $ResourcesPath "connect\instances"
                        if (Test-Path $connectPath) {
                            foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
                                $envName = $instanceDir.Name
                                break
                            }
                        }
                    }
                    
                    if ($envName) {
                        $ssmPath = "/connect/$envName/dynamodb/$(Get-SlugifiedName $tableName)/arn"
                        Add-ArnMapping -Arn $tableArn -SsmPath $ssmPath
                    }
                }
            }
        } catch {
            Write-Warning "Error processing DynamoDB file $($ddbFile.Name): $_"
        }
    }
}

# Process Bedrock Knowledge Bases
Write-Host "Processing Bedrock Knowledge Bases..." -ForegroundColor Cyan
$bedrockPath = Join-Path $ResourcesPath "bedrock_kb"
if (Test-Path $bedrockPath) {
    foreach ($kbDir in Get-ChildItem $bedrockPath -Directory) {
        $kbJsonPath = Join-Path $kbDir.FullName "kb.json"
        if (Test-Path $kbJsonPath) {
            try {
                # KB metadata currently not used for ARN mapping (KB ARN contains KB id, which is what we map)
                # $kbJson = Get-Content $kbJsonPath -Raw | ConvertFrom-Json
                
                # KB ARNs might be referenced in Lex bot intents
                # Check lexbots for KB references
                $lexBotsPath = Join-Path $ResourcesPath "lexbots"
                if (Test-Path $lexBotsPath) {
                    foreach ($botDir in Get-ChildItem $lexBotsPath -Directory) {
                        $intentsPath = Join-Path $botDir.FullName "expanded\BotLocales"
                        if (Test-Path $intentsPath) {
                            foreach ($localeDir in Get-ChildItem $intentsPath -Directory) {
                                $intentsDir = Join-Path $localeDir.FullName "Intents"
                                if (Test-Path $intentsDir) {
                                    foreach ($intentDir in Get-ChildItem $intentsDir -Directory) {
                                        $intentJsonPath = Join-Path $intentDir.FullName "Intent.json"
                                        if (Test-Path $intentJsonPath) {
                                            try {
                                                $intentJson = Get-Content $intentJsonPath -Raw | ConvertFrom-Json
                                                $intentJsonStr = $intentJson | ConvertTo-Json -Depth 10
                                                
                                                # Find KB ARNs in intent JSON
                                                $kbMatches = [regex]::Matches($intentJsonStr, 'arn:aws:bedrock:[^"\s}]+:knowledge-base/([^"\s}]+)')
                                                foreach ($kbMatch in $kbMatches) {
                                                    $kbArn = $kbMatch.Value
                                                    $accountPattern = ':' + $AccountIdFilter + ':'
                                                    if ($kbArn -match $accountPattern) {
                                                        $kbId = $kbMatch.Groups[1].Value
                                                        # Try to determine environment from bot usage
                                                        $connectPath = Join-Path $ResourcesPath "connect\instances"
                                                        if (Test-Path $connectPath) {
                                                            foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
                                                                $envName = $instanceDir.Name
                                                                $ssmPath = "/connect/$envName/bedrock/knowledge-bases/$kbId/arn"
                                                                Add-ArnMapping -Arn $kbArn -SsmPath $ssmPath
                                                            }
                                                        }
                                                    }
                                                }
                                            } catch {}
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            } catch {}
        }
    }
}

# Process Lex bots from inventory files (already done above, but also check raw bot exports)
Write-Host "Processing Lex bots..." -ForegroundColor Cyan
$lexBotsPath = Join-Path $ResourcesPath "lexbots"
if (Test-Path $lexBotsPath) {
    foreach ($botDir in Get-ChildItem $lexBotsPath -Directory) {
        $botJsonPath = Join-Path $botDir.FullName "expanded\Bot.json"
        if (Test-Path $botJsonPath) {
            try {
                $botJson = Get-Content $botJsonPath -Raw | ConvertFrom-Json
                $botName = $botJson.name
                $botId = $botJson.identifier
                
                # Bot alias ARNs are found in inventory files, but we can also check skipped_resources.json
                $connectPath = Join-Path $ResourcesPath "connect\instances"
                if (Test-Path $connectPath) {
                    foreach ($instanceDir in Get-ChildItem $connectPath -Directory) {
                        $envName = $instanceDir.Name
                        $skippedPath = Join-Path $instanceDir.FullName "skipped_resources.json"
                        if (Test-Path $skippedPath) {
                            try {
                                $skipped = Get-Content $skippedPath -Raw | ConvertFrom-Json
                                $skippedJson = $skipped | ConvertTo-Json -Depth 10
                                
                                # Find Lex bot alias ARNs
                                $lexMatches = [regex]::Matches($skippedJson, 'arn:aws:lex:[^"\s}]+:bot-alias/([^/]+)/([^"\s}]+)')
                                foreach ($match in $lexMatches) {
                                    $arn = $match.Value
                                    $accountPattern = ':' + $AccountIdFilter + ':'
                                    if ($arn -match $accountPattern) {
                                        $aliasBotId = $matches[1]
                                        $aliasId = $matches[2]
                                        
                                        if ($aliasBotId -eq $botId) {
                                            $ssmPath = "/connect/$envName/lex/$(Get-SlugifiedName $botName)/aliases/$aliasId/arn"
                                            Add-ArnMapping -Arn $arn -SsmPath $ssmPath
                                        }
                                    }
                                }
                            } catch {}
                        }
                    }
                }
            } catch {}
        }
    }
}

# Save mappings file
Write-Host ""
Write-Host "Saving mappings to $MappingsFile..." -ForegroundColor Cyan
$mappingsJson = $mappings | ConvertTo-Json -Depth 10
Set-Content -Path $MappingsFile -Value $mappingsJson

Write-Host ""
Write-Host "Processing complete!" -ForegroundColor Green
Write-Host "Total ARN mappings: $($mappings.arn_to_ssm_parameter.Count)" -ForegroundColor Green

