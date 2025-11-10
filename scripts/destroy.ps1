param(
  [string]$Project = $env:PROJECT,
  [string]$Environment = $env:ENVIRONMENT,
  [string]$Region = $env:AWS_REGION,
  [string]$Account = $env:AWS_ACCOUNT_ID,
  # Back-compat param name used internally throughout script
  [Alias('Profile')][string]$AwsProfile = $env:AWS_PROFILE,
  [switch]$RemoveBootstrap
)

$ErrorActionPreference = "Stop"

# Load .env values (parent .env then scripts\.env)
function Load-DotEnv {
  param([string[]]$Paths)
  foreach ($p in $Paths) {
    try {
      if (-not (Test-Path $p)) { continue }
      Write-Host "Loading environment from: $p" -ForegroundColor DarkGray
      foreach ($line in Get-Content -Path $p -Encoding UTF8) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith("#")) { continue }
        if ($t.StartsWith("export ")) { $t = $t.Substring(7).Trim() }
        $eq = $t.IndexOf("=")
        if ($eq -lt 1) { continue }
        $name = $t.Substring(0, $eq).Trim()
        $value = $t.Substring($eq + 1).Trim()
        if (($value.StartsWith("'") -and $value.EndsWith("'")) -or ($value.StartsWith('"') -and $value.EndsWith('"'))) {
          $value = $value.Substring(1, $value.Length - 2)
        }
        $value = [System.Environment]::ExpandEnvironmentVariables($value)
        if ($name) { Set-Item -Path env:$name -Value $value -Force | Out-Null }
      }
    } catch {
      Write-Host "Warning: failed to load .env file at $p : $_" -ForegroundColor Yellow
    }
  }
}
$parentEnv = Join-Path $PSScriptRoot "..\.env"
$scriptsEnv = Join-Path $PSScriptRoot ".env"
Load-DotEnv -Paths @($parentEnv, $scriptsEnv)

# Backfill missing parameters from environment after .env load
if ([string]::IsNullOrWhiteSpace($Project)) { $Project = $env:PROJECT }
if ([string]::IsNullOrWhiteSpace($Environment)) { $Environment = $env:ENVIRONMENT }
if ([string]::IsNullOrWhiteSpace($Region)) { $Region = $env:AWS_REGION }
if ([string]::IsNullOrWhiteSpace($Account)) { $Account = $env:AWS_ACCOUNT_ID }
if ([string]::IsNullOrWhiteSpace($AwsProfile)) { $AwsProfile = $env:AWS_PROFILE }

# Validate required parameters
if ([string]::IsNullOrEmpty($Project)) {
  Write-Host "Error: PROJECT parameter is required or must be set in environment variable `$env:PROJECT" -ForegroundColor Red
  exit 1
}

if ([string]::IsNullOrEmpty($Environment)) {
  Write-Host "Error: ENVIRONMENT parameter is required or must be set in environment variable `$env:ENVIRONMENT" -ForegroundColor Red
  exit 1
}

if ([string]::IsNullOrEmpty($Region)) {
  Write-Host "Error: AWS_REGION parameter is required or must be set in environment variable `$env:AWS_REGION" -ForegroundColor Red
  exit 1
}

if ([string]::IsNullOrEmpty($Account)) {
  Write-Host "Error: AWS_ACCOUNT_ID parameter is required or must be set in environment variable `$env:AWS_ACCOUNT_ID" -ForegroundColor Red
  exit 1
}

# Sanitize and validate profile values (ignore invalid like '--destroy')
if (-not [string]::IsNullOrWhiteSpace($AwsProfile)) { $AwsProfile = $AwsProfile.Trim() } else { $AwsProfile = $null }
if ($AwsProfile -and $AwsProfile.StartsWith("-")) {
  Write-Host "Warning: Ignoring invalid AWS profile value '$AwsProfile'." -ForegroundColor Yellow
  $AwsProfile = $null
}
if ($env:AWS_PROFILE) {
  $env:AWS_PROFILE = $env:AWS_PROFILE.Trim()
  if ($env:AWS_PROFILE.StartsWith("-")) {
    Write-Host "Warning: Detected invalid AWS_PROFILE environment value '$($env:AWS_PROFILE)'. Clearing it." -ForegroundColor Yellow
    Remove-Item Env:AWS_PROFILE -ErrorAction SilentlyContinue
  }
}

# Ensure all AWS CLI/CDK commands use the requested profile (already normalized above)
if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
$env:AWS_REGION = $Region
$env:AWS_DEFAULT_REGION = $Region
$env:AWS_SDK_LOAD_CONFIG = '1'

function aws {
  param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Args)
  $awsExe = (Get-Command aws.exe -ErrorAction SilentlyContinue).Source
  if (-not $awsExe) { $awsExe = "aws" }
  $finalArgs = @()
  $finalArgs += $Args
  $hasProfile = $false
  for ($i = 0; $i -lt $finalArgs.Count; $i++) {
    if ($finalArgs[$i] -eq "--profile") { $hasProfile = $true; break }
  }
  $profileValue = $AwsProfile
  if ([string]::IsNullOrWhiteSpace($profileValue)) { $profileValue = $env:AWS_PROFILE }
  if (-not $hasProfile -and -not [string]::IsNullOrWhiteSpace($profileValue)) {
    $profileValue = $profileValue.Trim()
    if ($profileValue -and -not ($profileValue.StartsWith("-"))) {
      $finalArgs += @("--profile", $profileValue)
    }
  }
  & $awsExe @finalArgs
}

# Initialize script-scoped variable for stack status cache
$script:stackStatusCache = $null

function Invoke-Quiet($ScriptBlock) {
  try { & $ScriptBlock } catch { }
}

# Safely parse JSON; return $null on parse errors
function Safe-FromJson {
  param([string]$Json)
  if (-not $Json) { return $null }
  try { return ($Json | ConvertFrom-Json) } catch { return $null }
}

# Normalize a role name that may include a path (e.g., "aws-service-role/lexv2.amazonaws.com/AWSServiceRoleForLexV2Bots")
function Normalize-RoleName {
  param([string]$Name)
  if (-not $Name) { return $Name }
  if ($Name.Contains('/')) { return ($Name.Split('/')[-1]) }
  return $Name
}

# Resolve a customer-managed policy ARN from a policy name
function Resolve-PolicyArnByName {
  param([string]$PolicyName)
  if (-not $PolicyName) { return $null }
  $query = "Policies[?PolicyName=='$PolicyName'].Arn"
  if ($AwsProfile) {
    $arn = aws iam list-policies --scope Local --query $query --output text --profile $AwsProfile 2>&1
  } else {
    $arn = aws iam list-policies --scope Local --query $query --output text 2>&1
  }
  if ($LASTEXITCODE -eq 0 -and $arn -and $arn -ne "None") { return $arn }
  return $null
}

# Detach and delete a managed policy completely (including non-default versions)
function Remove-ManagedPolicy {
  param([string]$PolicyArn)
  if (-not $PolicyArn) { return }
  try {
    # Detach from all entities
    if ($AwsProfile) {
      $entitiesJson = aws iam list-entities-for-policy --policy-arn $PolicyArn --output json --profile $AwsProfile 2>&1
    } else {
      $entitiesJson = aws iam list-entities-for-policy --policy-arn $PolicyArn --output json 2>&1
    }
    if ($LASTEXITCODE -eq 0 -and $entitiesJson) {
      $entities = $entitiesJson | ConvertFrom-Json
      foreach ($r in $entities.PolicyRoles) {
        $roleName = $r.RoleName
        if ($AwsProfile) { aws iam detach-role-policy --role-name $roleName --policy-arn $PolicyArn --profile $AwsProfile 2>&1 | Out-Null } else { aws iam detach-role-policy --role-name $roleName --policy-arn $PolicyArn 2>&1 | Out-Null }
      }
      foreach ($g in $entities.PolicyGroups) {
        $groupName = $g.GroupName
        if ($AwsProfile) { aws iam detach-group-policy --group-name $groupName --policy-arn $PolicyArn --profile $AwsProfile 2>&1 | Out-Null } else { aws iam detach-group-policy --group-name $groupName --policy-arn $PolicyArn 2>&1 | Out-Null }
      }
      foreach ($u in $entities.PolicyUsers) {
        $userName = $u.UserName
        if ($AwsProfile) { aws iam detach-user-policy --user-name $userName --policy-arn $PolicyArn --profile $AwsProfile 2>&1 | Out-Null } else { aws iam detach-user-policy --user-name $userName --policy-arn $PolicyArn 2>&1 | Out-Null }
      }
    }

    # Delete all non-default versions
    if ($AwsProfile) {
      $versionsJson = aws iam list-policy-versions --policy-arn $PolicyArn --output json --profile $AwsProfile 2>&1
    } else {
      $versionsJson = aws iam list-policy-versions --policy-arn $PolicyArn --output json 2>&1
    }
    if ($LASTEXITCODE -eq 0 -and $versionsJson) {
      $versions = $versionsJson | ConvertFrom-Json
      foreach ($v in $versions.Versions) {
        if (-not $v.IsDefaultVersion) {
          $vid = $v.VersionId
          if ($AwsProfile) { aws iam delete-policy-version --policy-arn $PolicyArn --version-id $vid --profile $AwsProfile 2>&1 | Out-Null } else { aws iam delete-policy-version --policy-arn $PolicyArn --version-id $vid 2>&1 | Out-Null }
        }
      }
    }

    # Delete the policy
    if ($AwsProfile) { aws iam delete-policy --policy-arn $PolicyArn --profile $AwsProfile 2>&1 | Out-Null } else { aws iam delete-policy --policy-arn $PolicyArn 2>&1 | Out-Null }
  } catch { Write-Host "  Error deleting managed policy $PolicyArn : $_" -ForegroundColor Red }
}

# Remove a role: detach all managed policies, delete all inline policies, remove from instance profiles, then delete
function Remove-RoleCompletely {
  param([string]$RoleName)
  if (-not $RoleName) { return }
  $role = Normalize-RoleName -Name $RoleName
  try {
    # Detach managed policies
    if ($AwsProfile) { $attachedJson = aws iam list-attached-role-policies --role-name $role --output json --profile $AwsProfile 2>&1 } else { $attachedJson = aws iam list-attached-role-policies --role-name $role --output json 2>&1 }
    if ($LASTEXITCODE -eq 0 -and $attachedJson) {
      $attached = $attachedJson | ConvertFrom-Json
      foreach ($p in $attached.AttachedPolicies) {
        $arn = $p.PolicyArn
        if ($AwsProfile) { aws iam detach-role-policy --role-name $role --policy-arn $arn --profile $AwsProfile 2>&1 | Out-Null } else { aws iam detach-role-policy --role-name $role --policy-arn $arn 2>&1 | Out-Null }
      }
    }

    # Delete inline policies
    if ($AwsProfile) { $inlineJson = aws iam list-role-policies --role-name $role --output json --profile $AwsProfile 2>&1 } else { $inlineJson = aws iam list-role-policies --role-name $role --output json 2>&1 }
    if ($LASTEXITCODE -eq 0 -and $inlineJson) {
      $inline = $inlineJson | ConvertFrom-Json
      foreach ($pn in $inline.PolicyNames) {
        if ($AwsProfile) { aws iam delete-role-policy --role-name $role --policy-name $pn --profile $AwsProfile 2>&1 | Out-Null } else { aws iam delete-role-policy --role-name $role --policy-name $pn 2>&1 | Out-Null }
      }
    }

    # Remove from instance profiles and delete empty profiles that match our prefix
    if ($AwsProfile) { $profilesJson = aws iam list-instance-profiles-for-role --role-name $role --output json --profile $AwsProfile 2>&1 } else { $profilesJson = aws iam list-instance-profiles-for-role --role-name $role --output json 2>&1 }
    if ($LASTEXITCODE -eq 0 -and $profilesJson) {
      $profiles = $profilesJson | ConvertFrom-Json
      foreach ($ip in $profiles.InstanceProfiles) {
        $ipName = $ip.InstanceProfileName
        if ($AwsProfile) { aws iam remove-role-from-instance-profile --instance-profile-name $ipName --role-name $role --profile $AwsProfile 2>&1 | Out-Null } else { aws iam remove-role-from-instance-profile --instance-profile-name $ipName --role-name $role 2>&1 | Out-Null }
        # If profile name includes our prefix, attempt delete
        if ($ipName -like "$stackPrefix*") {
          if ($AwsProfile) { aws iam delete-instance-profile --instance-profile-name $ipName --profile $AwsProfile 2>&1 | Out-Null } else { aws iam delete-instance-profile --instance-profile-name $ipName 2>&1 | Out-Null }
        }
      }
    }

    # Finally, delete the role
    if ($AwsProfile) { aws iam delete-role --role-name $role --profile $AwsProfile 2>&1 | Out-Null } else { aws iam delete-role --role-name $role 2>&1 | Out-Null }
  } catch { Write-Host "  Error deleting role $role : $_" -ForegroundColor Red }
}

# Delete a service-linked role and wait for completion
function Remove-ServiceLinkedRole {
  param([string]$RoleName,[int]$TimeoutSeconds=600)
  if (-not $RoleName) { return }
  $role = Normalize-RoleName -Name $RoleName
  try {
    if ($AwsProfile) {
      $delJson = aws iam delete-service-linked-role --role-name $role --output json --profile $AwsProfile 2>&1
    } else {
      $delJson = aws iam delete-service-linked-role --role-name $role --output json 2>&1
    }
    if ($LASTEXITCODE -ne 0 -or -not $delJson) { return }
    $task = $delJson | ConvertFrom-Json
    $taskId = $task.DeletionTaskId
    if (-not $taskId) { return }
    # Poll for deletion status up to the timeout
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
      Start-Sleep -Seconds 5
      if ($AwsProfile) { $stJson = aws iam get-service-linked-role-deletion-status --deletion-task-id $taskId --output json --profile $AwsProfile 2>&1 } else { $stJson = aws iam get-service-linked-role-deletion-status --deletion-task-id $taskId --output json 2>&1 }
      if ($LASTEXITCODE -eq 0 -and $stJson) {
        $st = $stJson | ConvertFrom-Json
        if ($st.Status -eq 'SUCCEEDED') { break }
        if ($st.Status -eq 'FAILED') { Write-Host "  SLR deletion failed for ${role}: $($st.Reason)" -ForegroundColor Yellow; break }
      }
    }
  } catch { Write-Host "  Error deleting service-linked role $role : $_" -ForegroundColor Red }
}

# Get IAM resources from a stack's resources
function Get-StackIamResources {
  param([string]$Name)
  $roles = @(); $policies = @(); $managed = @(); $slr = @()
  try {
    if ($AwsProfile) {
      $resJson = aws cloudformation list-stack-resources --stack-name $Name --region $Region --output json --profile $AwsProfile 2>&1
    } else {
      $resJson = aws cloudformation list-stack-resources --stack-name $Name --region $Region --output json 2>&1
    }
    if ($LASTEXITCODE -ne 0 -or -not $resJson) { return [PSCustomObject]@{ Roles=$roles; Policies=$policies; ManagedPolicies=$managed; ServiceLinkedRoles=$slr } }
    $res = $resJson | ConvertFrom-Json
    foreach ($r in $res.StackResourceSummaries) {
      switch ($r.ResourceType) {
        'AWS::IAM::Role'            { $roles += $r.PhysicalResourceId }
        'AWS::IAM::Policy'          { $policies += $r.PhysicalResourceId }
        'AWS::IAM::ManagedPolicy'   { $managed += $r.PhysicalResourceId }
        'AWS::IAM::ServiceLinkedRole' { $slr += $r.PhysicalResourceId }
      }
    }
  } catch { }
  return [PSCustomObject]@{ Roles=$roles; Policies=$policies; ManagedPolicies=$managed; ServiceLinkedRoles=$slr }
}

# Discover service-linked roles for specific AWS services (and optionally any SLRs)
function Discover-ServiceLinkedRoles {
  param([string[]]$ServiceNames = @())
  $found = @()
  try {
    $marker = $null
    do {
      $args = @("iam","list-roles","--output","json")
      if ($AwsProfile) { $args += @("--profile", $AwsProfile) }
      if ($marker) { $args += @("--marker", $marker) }
      $resp = & aws $args 2>&1
      if ($LASTEXITCODE -ne 0 -or -not $resp) { break }
      $obj = $resp | ConvertFrom-Json
      foreach ($r in $obj.Roles) {
        if ($r.Path -like "/aws-service-role/*") {
          $include = $true
          if ($ServiceNames -and $ServiceNames.Count -gt 0) {
            $include = $false
            foreach ($svc in $ServiceNames) {
              if ($r.Path -like "/aws-service-role/$svc/*") { $include = $true; break }
            }
          }
          if ($include) { $found += $r.RoleName }
        }
      }
      $marker = $obj.Marker
    } while ($obj.IsTruncated)
  } catch { }
  return ($found | Where-Object { $_ } | Select-Object -Unique)
}

# ----------------------- LEX V2 HELPERS -----------------------
# Get all Lex V2 bots whose names start with the stack prefix
function Get-LexBotsByPrefix {
  param([string]$Prefix)
  $bots = @()
  try {
    if ($AwsProfile) {
      $botsJson = aws lex-models-v2 list-bots --max-results 1000 --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $botsJson = aws lex-models-v2 list-bots --max-results 1000 --region $Region --output json 2>&1
    }
    if ($LASTEXITCODE -eq 0 -and $botsJson) {
      $obj = $botsJson | ConvertFrom-Json
      foreach ($b in $obj.botSummaries) {
        if ($b.botName -like "$Prefix*") { $bots += $b }
      }
    }
  } catch { }
  return $bots
}

# Get ALL Lex V2 bots in the region (handles pagination)
function Get-AllLexBots {
  $bots = @()
  try {
    $nextToken = $null
    do {
      if ($AwsProfile) {
        $args = @("lex-models-v2","list-bots","--max-results","1000","--region",$Region,"--profile",$AwsProfile,"--output","json")
      } else {
        $args = @("lex-models-v2","list-bots","--max-results","1000","--region",$Region,"--output","json")
      }
      if ($nextToken) { $args += @("--next-token", $nextToken) }
      $resp = & aws $args 2>&1
      if ($LASTEXITCODE -ne 0 -or -not $resp) { break }
      $obj = Safe-FromJson -Json $resp
      if ($obj -and $obj.botSummaries) { $bots += $obj.botSummaries }
      $nextToken = $obj.nextToken
    } while ($nextToken)
  } catch { }
  return $bots
}

# Describe a Lex bot and return status (or $null if not found)
function Get-LexBotStatus {
  param([string]$BotId)
  try {
    if ($AwsProfile) {
      $desc = aws lex-models-v2 describe-bot --bot-id $BotId --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $desc = aws lex-models-v2 describe-bot --bot-id $BotId --region $Region --output json 2>&1
    }
    if ($LASTEXITCODE -eq 0 -and $desc) { return ($desc | ConvertFrom-Json).botStatus }
  } catch { }
  return $null
}

# Wait until the bot is not Importing/Creating/Updating (or timeout)
function Wait-LexBotReady {
  param([string]$BotId,[int]$TimeoutSeconds=600)
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  while ((Get-Date) -lt $deadline) {
    $status = Get-LexBotStatus -BotId $BotId
    if (-not $status) { return }
    if ($status -notin @('Importing','Creating','Updating')) { return }
    Start-Sleep -Seconds 5
  }
}

# Wait until the bot no longer exists
function Wait-LexBotDeleted {
  param([string]$BotId,[int]$TimeoutSeconds=600)
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  while ((Get-Date) -lt $deadline) {
    $status = Get-LexBotStatus -BotId $BotId
    if (-not $status) { return }
    if ($status -eq 'Deleting') { Start-Sleep -Seconds 5; continue }
    Start-Sleep -Seconds 5
  }
}

# Remove all aliases for a bot
function Remove-LexBotAliases {
  param([string]$BotId)
  try {
    if ($AwsProfile) {
      $aliasesJson = aws lex-models-v2 list-bot-aliases --bot-id $BotId --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $aliasesJson = aws lex-models-v2 list-bot-aliases --bot-id $BotId --region $Region --output json 2>&1
    }
    if ($LASTEXITCODE -eq 0 -and $aliasesJson) {
      $aliases = $aliasesJson | ConvertFrom-Json
      foreach ($a in $aliases.botAliasSummaries) {
        $aliasId = $a.botAliasId
        if ($AwsProfile) { aws lex-models-v2 delete-bot-alias --bot-id $BotId --bot-alias-id $aliasId --region $Region --profile $AwsProfile 2>&1 | Out-Null } else { aws lex-models-v2 delete-bot-alias --bot-id $BotId --bot-alias-id $aliasId --region $Region 2>&1 | Out-Null }
      }
    }
  } catch { }
}

# Fully remove a Lex bot: wait until ready, delete aliases, delete the bot, wait for deletion
function Remove-LexBot {
  param([string]$BotId,[string]$BotName)
  Write-Host "  Processing Lex bot: $BotName ($BotId)" -ForegroundColor Yellow
  Wait-LexBotReady -BotId $BotId -TimeoutSeconds 900
  Remove-LexBotAliases -BotId $BotId
  if ($AwsProfile) { aws lex-models-v2 delete-bot --bot-id $BotId --region $Region --profile $AwsProfile 2>&1 | Out-Null } else { aws lex-models-v2 delete-bot --bot-id $BotId --region $Region 2>&1 | Out-Null }
  Wait-LexBotDeleted -BotId $BotId -TimeoutSeconds 900
}

# 1) Resolve names used by stacks/resources
$pipelineStackName = "$Project-$Environment-pipeline"
$instanceAlias = "$Project-$Environment"
$stackPrefix = "$Project-$Environment"

# Function to discover all stacks matching the prefix
function Get-CloudFormationStacksByPrefix {
  param([string]$Prefix)
  
  Write-Host "Discovering CloudFormation stacks with prefix: $Prefix" -ForegroundColor Yellow
  
  try {
    $oldErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    # List all stacks (excluding deleted ones) to catch all statuses including REVIEW_IN_PROGRESS
    # Omitting --stack-status-filter gets all stacks in any state except DELETE_COMPLETE
    $stacksJson = aws cloudformation list-stacks --region $Region --output json 2>&1
    $ErrorActionPreference = $oldErrorAction
    if ($LASTEXITCODE -ne 0) {
      Write-Host "  Error listing stacks: $stacksJson" -ForegroundColor Red
      return @()
    }
    
    $stacksObj = $stacksJson | ConvertFrom-Json
    $matchingStacks = @()
    $matchingStacksWithStatus = @{}
    
    foreach ($stack in $stacksObj.StackSummaries) {
      $stackName = $stack.StackName
      $stackStatus = $stack.StackStatus
      # Match stacks that start with the prefix and skip DELETE_COMPLETE
      # Also handle nested stack names (e.g., "ParentStack-ChildStack-ABC123")
      if ($stackName -like "$Prefix*" -and $stackStatus -ne "DELETE_COMPLETE") {
        # Check if this is a nested stack (has parent stack name pattern)
        # Nested stacks are usually auto-generated and should be handled by parent deletion
        # But we'll include them anyway to be safe
        $matchingStacks += $stackName
        $matchingStacksWithStatus[$stackName] = $stackStatus
        Write-Host "    Found: $stackName (Status: $stackStatus)" -ForegroundColor Gray
      }
    }
    
    # Store status info for later display
    $script:stackStatusCache = $matchingStacksWithStatus
    
    return $matchingStacks
  } catch {
    Write-Host "  Error discovering stacks: $_" -ForegroundColor Red
    return @()
  }
}

# Helper: Delete a CFN stack by name and wait
function Remove-CFNStack([string]$Name) {
  if (-not $Name) { return }
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  # Check stack status first
  $stackInfo = aws cloudformation describe-stacks --stack-name $Name --region $Region --output json 2>&1
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  Stack $Name does not exist or cannot be accessed, skipping..." -ForegroundColor Gray
    return
  }
  
  try {
    $stackObj = $stackInfo | ConvertFrom-Json
    $stackStatus = $stackObj.Stacks[0].StackStatus
    
    Write-Host "Deleting stack $Name (Status: $stackStatus)" -ForegroundColor Yellow
    
    # If stack is in DELETE_FAILED state, we need to retry deletion
    if ($stackStatus -eq "DELETE_FAILED") {
      Write-Host "  Stack is in DELETE_FAILED state, retrying deletion..." -ForegroundColor Yellow
      # For DELETE_FAILED stacks, we need to manually remove blocking resources first
      # or retry the delete. Let's try deleting again.
      # Note: You may need to manually resolve blocking resources before retrying
    }
    
    # Delete the stack
    aws cloudformation delete-stack --stack-name $Name --region $Region 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
      Write-Host "  Warning: Failed to initiate stack deletion: $Name" -ForegroundColor Red
      return
    }
    
    # Wait for deletion with timeout handling
    Write-Host "  Waiting for stack deletion to complete..." -ForegroundColor Gray
    aws cloudformation wait stack-delete-complete --stack-name $Name --region $Region 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
      Write-Host "  [OK] Stack $Name deleted successfully" -ForegroundColor Green
    } else {
      Write-Host "  Warning: Stack deletion did not complete for: $Name" -ForegroundColor Yellow
      # If custom resource BucketDeployment or S3AutoDeleteObjects are present, reissue delete retaining them
      try {
        if ($AwsProfile) {
          $resJson = aws cloudformation list-stack-resources --stack-name $Name --region $Region --output json --profile $AwsProfile 2>&1
        } else {
          $resJson = aws cloudformation list-stack-resources --stack-name $Name --region $Region --output json 2>&1
        }
        if ($LASTEXITCODE -eq 0 -and $resJson) {
          $res = $resJson | ConvertFrom-Json
          $retainIds = @()
          foreach ($r in $res.StackResourceSummaries) {
            if ($r.ResourceType -in @("Custom::CDKBucketDeployment","Custom::S3AutoDeleteObjects")) {
              $retainIds += $r.LogicalResourceId
            }
          }
          $retainIds = $retainIds | Where-Object { $_ } | Select-Object -Unique
          if ($retainIds.Count -gt 0) {
            Write-Host "  Retrying deletion retaining custom resources: $([string]::Join(', ',$retainIds))" -ForegroundColor Yellow
            $retainArgs = @("cloudformation","delete-stack","--stack-name",$Name,"--region",$Region,"--retain-resources")
            $retainArgs += $retainIds
            if ($AwsProfile) { $retainArgs += @("--profile",$AwsProfile) }
            & aws $retainArgs 2>&1 | Out-Null
            aws cloudformation wait stack-delete-complete --stack-name $Name --region $Region 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) {
              Write-Host "  [OK] Stack $Name deleted successfully (custom resources retained)" -ForegroundColor Green
            } else {
              Write-Host "  Warning: Retained-delete also did not complete for $Name" -ForegroundColor Yellow
              Write-Host "  Check status with: aws cloudformation describe-stacks --stack-name $Name --region $Region" -ForegroundColor Gray
            }
          } else {
            Write-Host "  No known blocking custom resources found. Check stack events for details." -ForegroundColor Yellow
          }
        }
      } catch {
        Write-Host "  Warning: Could not retry delete with retained resources: $_" -ForegroundColor Yellow
        Write-Host "  Check status with: aws cloudformation describe-stacks --stack-name $Name --region $Region" -ForegroundColor Gray
      }
    }
  } catch {
    Write-Host "  Error deleting stack $Name : $_" -ForegroundColor Red
  }
}

# 2) Discover all stacks matching the prefix pattern
Write-Host "Discovering all stacks with prefix: $stackPrefix" -ForegroundColor Cyan
$allStacks = Get-CloudFormationStacksByPrefix -Prefix $stackPrefix

if ($allStacks.Count -gt 0) {
  Write-Host "Found $($allStacks.Count) stack(s) matching prefix '$stackPrefix':" -ForegroundColor Cyan
  # Display stacks with their status (from cache if available)
  foreach ($stackName in $allStacks) {
    if ($script:stackStatusCache -and $script:stackStatusCache.ContainsKey($stackName)) {
      $status = $script:stackStatusCache[$stackName]
      Write-Host "  - $stackName (Status: $status)" -ForegroundColor Gray
    } else {
      Write-Host "  - $stackName" -ForegroundColor Gray
    }
  }
  Write-Host ""

  # Discover IAM resources from stacks for later cleanup
  Write-Host "Scanning stacks for IAM Roles, Policies, and Service-Linked Roles..." -ForegroundColor Cyan
  $discoveredRoleNames = @()
  $discoveredPolicyNames = @()
  $discoveredManagedPolicyNames = @()
  $discoveredSlrNames = @()
  foreach ($stackName in $allStacks) {
    $iamRes = Get-StackIamResources -Name $stackName
    if ($iamRes) {
      if ($iamRes.Roles) { $discoveredRoleNames += $iamRes.Roles }
      if ($iamRes.Policies) { $discoveredPolicyNames += $iamRes.Policies }
      if ($iamRes.ManagedPolicies) { $discoveredManagedPolicyNames += $iamRes.ManagedPolicies }
      if ($iamRes.ServiceLinkedRoles) { $discoveredSlrNames += $iamRes.ServiceLinkedRoles }
    }
  }
  $discoveredRoleNames = $discoveredRoleNames | Where-Object { $_ } | Select-Object -Unique
  $discoveredPolicyNames = $discoveredPolicyNames | Where-Object { $_ } | Select-Object -Unique
  $discoveredManagedPolicyNames = $discoveredManagedPolicyNames | Where-Object { $_ } | Select-Object -Unique
  $discoveredSlrNames = $discoveredSlrNames | Where-Object { $_ } | Select-Object -Unique

  Write-Host "Discovered IAM resources:" -ForegroundColor Gray
  Write-Host "  Roles: $($discoveredRoleNames.Count)" -ForegroundColor Gray
  Write-Host "  Inline Policies (by name): $($discoveredPolicyNames.Count)" -ForegroundColor Gray
  Write-Host "  Managed Policies (by name): $($discoveredManagedPolicyNames.Count)" -ForegroundColor Gray
  Write-Host "  Service-Linked Roles: $($discoveredSlrNames.Count)" -ForegroundColor Gray
} else {
  Write-Host "No stacks found with prefix: $stackPrefix" -ForegroundColor Yellow
  Write-Host ""
  Write-Host "Note: If you expected to find stacks, check:" -ForegroundColor Yellow
  Write-Host "  1. PROJECT and ENVIRONMENT environment variables are set correctly" -ForegroundColor Gray
  $__currProf = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "<none>" } else { $AwsProfile }
  Write-Host "  2. You're using the correct AWS profile (current: $__currProf)" -ForegroundColor Gray
  Write-Host "  3. You're in the correct region (current: $Region)" -ForegroundColor Gray
  Write-Host "  4. Stacks might have been deleted already" -ForegroundColor Gray
  Write-Host ""
  Write-Host "You can manually list all stacks with:" -ForegroundColor Yellow
  $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
  Write-Host "  aws cloudformation list-stacks --region $Region$__profilePart --output table" -ForegroundColor Gray
  Write-Host ""
}

# 3) Stacks are deleted first in dependency order. We intentionally skip pre-CDK pipeline destroy.

# (Removed) Pre-clean pipeline artifacts buckets — S3 cleanup now runs after stack deletions.

# 3.5) Pre-clean Lex V2 bots to avoid CFN delete failures when bots are Importing
Write-Host "Pre-cleaning Lex V2 bots matching prefix: $stackPrefix" -ForegroundColor Cyan
try {
  $bots = Get-LexBotsByPrefix -Prefix $stackPrefix
  if ($bots.Count -gt 0) {
    Write-Host "  Found $($bots.Count) Lex bot(s) to remove before stack deletion" -ForegroundColor Yellow
    foreach ($b in $bots) { Remove-LexBot -BotId $b.botId -BotName $b.botName }
  } else {
    Write-Host "  No Lex bots found for prefix: $stackPrefix" -ForegroundColor Gray
  }
} catch { Write-Host "  Error during Lex bot pre-clean: $_" -ForegroundColor Red }

# 4) Destroy all discovered stacks via CloudFormation
Write-Host "Destroying all discovered stacks (CloudFormation)" -ForegroundColor Cyan

# Track stacks to delete, prioritizing known stacks first (for dependency order)
$stacksToDelete = @()

# Add known stack patterns in dependency-aware order.
# Note: CDK Pipelines prefix each stack with the stage name, resulting in names like:
#   {project}-{environment}-{project}-{environment}-{stack-type}
# We include both forms (with and without the stage prefix) to match either deployment mode.
$stagePrefix = "$Project-$Environment-"
$knownStacks = @(
  # 1) Contact flow stacks (importers of prompts/lex/etc.) - delete first
  "$stagePrefix" + "$Project-$Environment-flows",
  "$stagePrefix" + "flows",
  "$stagePrefix" + "$Project-$Environment-inqueue",
  "$stagePrefix" + "inqueue",

  # 2) Application runtime stacks used by flows
  "$stagePrefix" + "$Project-$Environment-lambda",
  "$stagePrefix" + "lambda",
  "$stagePrefix" + "$Project-$Environment-ddb",
  "$stagePrefix" + "$Project-$Environment-dynamodb",
  "$stagePrefix" + "ddb",
  "$stagePrefix" + "dynamodb",

  # 3) Other Connect config stacks (do not import from external-refs)
  "$stagePrefix" + "$Project-$Environment-modules",
  "$stagePrefix" + "modules",
  "$stagePrefix" + "$Project-$Environment-queues",
  "$stagePrefix" + "queues",
  "$stagePrefix" + "$Project-$Environment-hours",
  "$stagePrefix" + "hours",

  # 4) External references (exports consumed by flows/inqueue) - delete after importers
  "$stagePrefix" + "$Project-$Environment-external-refs",
  "$stagePrefix" + "external-refs",
  "$stagePrefix" + "external",

  # 5) Core (foundational) - delete near the end
  "$stagePrefix" + "$Project-$Environment-core",
  "$stagePrefix" + "core",

  # 6) Pipeline stack (delete last)
  $pipelineStackName
)

# Add known stacks first (in dependency order)
foreach ($knownStack in $knownStacks) {
  if ($allStacks -contains $knownStack) {
    $stacksToDelete += $knownStack
  }
}

# Add any other discovered stacks that aren't in the known list
foreach ($stackName in $allStacks) {
  if ($stacksToDelete -notcontains $stackName) {
    $stacksToDelete += $stackName
  }
}

# Delete stacks
Write-Host "Stacks to delete (in dependency order):" -ForegroundColor Cyan
foreach ($stackName in $stacksToDelete) {
  Write-Host "  - $stackName" -ForegroundColor Gray
}
Write-Host ""

# (Moved) IAM and SLR cleanup now runs after stack deletions.

foreach ($stackName in $stacksToDelete) {
  Remove-CFNStack -Name $stackName
}

# Re-discover any remaining stacks (in case pipeline created more during deletion)
Write-Host "Checking for any remaining stacks..." -ForegroundColor Cyan
$remainingStacks = Get-CloudFormationStacksByPrefix -Prefix $stackPrefix
if ($remainingStacks.Count -gt 0) {
  Write-Host "Found $($remainingStacks.Count) remaining stack(s), deleting..." -ForegroundColor Yellow
  foreach ($stackName in $remainingStacks) {
    Remove-CFNStack -Name $stackName
  }
}

# 10) IAM cleanup: remove roles, managed policies, and service-linked roles (post-stack)
Write-Host "Cleaning up IAM roles, managed policies, and service-linked roles" -ForegroundColor Cyan
try {
  $oldEA_GlobalIam = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  $roleNamesToDelete = @()
  $policyNamesToDelete = @()
  $slrNamesToDelete = @()

  if ($discoveredRoleNames) { $roleNamesToDelete += $discoveredRoleNames }
  if ($discoveredPolicyNames) { $policyNamesToDelete += $discoveredPolicyNames }
  if ($discoveredManagedPolicyNames) { $policyNamesToDelete += $discoveredManagedPolicyNames }
  if ($discoveredSlrNames) { $slrNamesToDelete += $discoveredSlrNames }

  if ($AwsProfile) { $rolesJson = aws iam list-roles --output json --profile $AwsProfile 2>&1 } else { $rolesJson = aws iam list-roles --output json 2>&1 }
  if ($LASTEXITCODE -eq 0 -and $rolesJson) {
    $rolesObj = Safe-FromJson -Json $rolesJson
    if ($rolesObj -and $rolesObj.Roles) {
      foreach ($r in $rolesObj.Roles) {
        if ($r.RoleName -like "$stackPrefix*") { $roleNamesToDelete += $r.RoleName }
      }
    }
  }

  if ($AwsProfile) { $polJson = aws iam list-policies --scope Local --only-attached false --output json --profile $AwsProfile 2>&1 } else { $polJson = aws iam list-policies --scope Local --only-attached false --output json 2>&1 }
  if ($LASTEXITCODE -eq 0 -and $polJson) {
    $polObj = Safe-FromJson -Json $polJson
    if ($polObj -and $polObj.Policies) {
      foreach ($p in $polObj.Policies) {
        if ($p.PolicyName -like "$stackPrefix*") { $policyNamesToDelete += $p.PolicyName }
      }
    }
  }

  $roleNamesToDelete = $roleNamesToDelete | Where-Object { $_ } | Select-Object -Unique
  $policyNamesToDelete = $policyNamesToDelete | Where-Object { $_ } | Select-Object -Unique
  $slrNamesToDelete = $slrNamesToDelete | Where-Object { $_ } | Select-Object -Unique

  Write-Host "  Roles to consider: $($roleNamesToDelete.Count)" -ForegroundColor Gray
  Write-Host "  Managed/Inline Policies to consider (by name): $($policyNamesToDelete.Count)" -ForegroundColor Gray
  Write-Host "  Service-Linked Roles to consider: $($slrNamesToDelete.Count)" -ForegroundColor Gray
  if ($slrNamesToDelete.Count -gt 0) {
    Write-Host "    SLR candidates: $([string]::Join(', ', $slrNamesToDelete))" -ForegroundColor DarkGray
  }

  try {
    foreach ($pname in $policyNamesToDelete) {
      $arn = Resolve-PolicyArnByName -PolicyName $pname
      if ($arn) {
        Write-Host "  Deleting managed policy: $pname ($arn)" -ForegroundColor Yellow
        Remove-ManagedPolicy -PolicyArn $arn
      }
    }
  } catch { Write-Host "  Warning deleting managed policies: $_" -ForegroundColor Yellow }

  try {
    foreach ($rname in $roleNamesToDelete) {
      $isSlr = $false
      $norm = Normalize-RoleName -Name $rname
      if ($AwsProfile) { $roleJson = aws iam get-role --role-name $norm --output json --profile $AwsProfile 2>&1 } else { $roleJson = aws iam get-role --role-name $norm --output json 2>&1 }
      if ($LASTEXITCODE -eq 0 -and $roleJson) {
        try { $rObj = $roleJson | ConvertFrom-Json; if ($rObj.Role.Path -like "/aws-service-role/*") { $isSlr = $true } } catch { $isSlr = $false }
      }
      if (-not $isSlr) {
        Write-Host "  Deleting role: $norm" -ForegroundColor Yellow
        Remove-RoleCompletely -RoleName $norm
      }
    }
  } catch { Write-Host "  Warning deleting roles: $_" -ForegroundColor Yellow }

  try {
    foreach ($slr in $slrNamesToDelete) {
      $name = Normalize-RoleName -Name $slr
      if ($AwsProfile) { $probe = aws iam get-role --role-name $name --output json --profile $AwsProfile 2>&1 } else { $probe = aws iam get-role --role-name $name --output json 2>&1 }
      if ($LASTEXITCODE -eq 0 -and $probe) {
        Write-Host "  Deleting service-linked role: $name" -ForegroundColor Yellow
        Remove-ServiceLinkedRole -RoleName $name
      }
    }
  } catch { Write-Host "  Warning deleting service-linked roles: $_" -ForegroundColor Yellow }
} catch {
  Write-Host "  Warning during IAM cleanup (continuing): $_" -ForegroundColor Yellow
} finally {
  if ($oldEA_GlobalIam) { $ErrorActionPreference = $oldEA_GlobalIam }
}

# Ensure Lex V2 service-linked role is removed even if it wasn't discovered from stacks
try {
  $lexSlrName = "AWSServiceRoleForLexV2Bots"
  if ($AwsProfile) {
    $probe = aws iam get-role --role-name $lexSlrName --output json --profile $AwsProfile 2>&1
  } else {
    $probe = aws iam get-role --role-name $lexSlrName --output json 2>&1
  }
  if ($LASTEXITCODE -eq 0 -and $probe) {
    Write-Host "  Deleting Lex V2 service-linked role: $lexSlrName" -ForegroundColor Yellow
    Remove-ServiceLinkedRole -RoleName $lexSlrName -TimeoutSeconds 600
  } else {
    Write-Host "  Lex V2 service-linked role not found (may already be deleted)." -ForegroundColor Gray
  }
} catch {
  Write-Host "  Warning deleting Lex V2 service-linked role: $_" -ForegroundColor Yellow
}
# 5) Optionally remove bootstrap
$__doRemoveBootstrap = $true
if ($PSBoundParameters.ContainsKey('RemoveBootstrap')) { $__doRemoveBootstrap = [bool]$RemoveBootstrap }
if ($__doRemoveBootstrap) {
  Write-Host "Removing CDK bootstrap resources (CDKToolkit + assets bucket)" -ForegroundColor Cyan
  # Determine CDK assets bucket name and attempt to empty it to prevent DELETE_FAILED
  $bucketQualifier = if ([string]::IsNullOrWhiteSpace($env:CDK_QUALIFIER)) { "hnb659fds" } else { $env:CDK_QUALIFIER.Trim() }
  $assetsBucket = "cdk-$bucketQualifier-assets-$Account-$Region"
  # Enforce that the active AWS CLI identity matches the configured Account to avoid cross-account access attempts
  try {
    $__id = aws sts get-caller-identity --region $Region 2>&1
    if ($LASTEXITCODE -eq 0 -and $__id) {
      $__idObj = $__id | ConvertFrom-Json
      if ($__idObj -and $__idObj.Account -and $__idObj.Account -ne $Account) {
        Write-Host ("  Skipping bootstrap removal: active AWS CLI account ({0}) != configured Account ({1})." -f $__idObj.Account, $Account) -ForegroundColor Yellow
        Write-Host "  Tip: set AWS_PROFILE for the target account or pass -Account to match your credentials." -ForegroundColor Yellow
        # Skip bucket empty/delete and CDKToolkit removal to avoid AccessDenied in another account
        return
      }
    }
  } catch { }
  Write-Host "  Emptying CDK assets bucket (if exists): $assetsBucket" -ForegroundColor Gray
  Invoke-Quiet { aws s3 rm "s3://$assetsBucket" --recursive --region $Region }
  # Initiate CDKToolkit stack deletion and wait
  Invoke-Quiet { aws cloudformation delete-stack --stack-name CDKToolkit --region $Region }
  Write-Host "  Waiting for CDKToolkit stack deletion to complete (if present)..." -ForegroundColor Gray
  Invoke-Quiet { aws cloudformation wait stack-delete-complete --stack-name CDKToolkit --region $Region }
  # Best-effort direct bucket deletion if stack did not remove it
  $oldEA_boot = $ErrorActionPreference; $ErrorActionPreference = "SilentlyContinue"
  aws s3api head-bucket --bucket $assetsBucket --region $Region 2>&1 | Out-Null
  $exists = ($LASTEXITCODE -eq 0)
  $ErrorActionPreference = $oldEA_boot
  if ($exists) {
    Write-Host "  Deleting CDK assets bucket directly: $assetsBucket" -ForegroundColor Yellow
    Invoke-Quiet { aws s3api delete-bucket --bucket $assetsBucket --region $Region }
  }
}

Write-Host ""
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Post-destruction resource checks" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# 6) Delete Amazon Connect instances
Write-Host "Checking for Amazon Connect instances with alias: $instanceAlias" -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  # Try with profile parameter if specified
  if ($AwsProfile) {
    $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
  } else {
    $instancesJson = aws connect list-instances --region $Region --output json 2>&1
  }
  
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $instancesJson) {
    $instancesObj = $instancesJson | ConvertFrom-Json
    $matchingInstances = @()
    
    foreach ($instance in $instancesObj.InstanceSummaryList) {
      if ($instance.InstanceAlias -eq $instanceAlias) {
        $matchingInstances += $instance
      }
    }
    
    if ($matchingInstances.Count -gt 0) {
      Write-Host "  Found $($matchingInstances.Count) Amazon Connect instance(s) to delete:" -ForegroundColor Yellow
      foreach ($instance in $matchingInstances) {
        Write-Host "    - Instance ID: $($instance.Id), Alias: $($instance.InstanceAlias), Status: $($instance.InstanceStatus)" -ForegroundColor Yellow
        Write-Host "      ARN: $($instance.Arn)" -ForegroundColor Gray
        
        # Delete the Connect instance
        Write-Host "    Deleting instance $($instance.Id)..." -ForegroundColor Yellow
        $oldErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        
        if ($AwsProfile) {
          $deleteResult = aws connect delete-instance --instance-id $instance.Id --region $Region --profile $AwsProfile 2>&1
        } else {
          $deleteResult = aws connect delete-instance --instance-id $instance.Id --region $Region 2>&1
        }
        
        $ErrorActionPreference = $oldErrorAction
        
        if ($LASTEXITCODE -eq 0) {
          Write-Host "    [OK] Instance $($instance.Id) deletion initiated successfully" -ForegroundColor Green
        } else {
          Write-Host "    [FAIL] Failed to delete instance $($instance.Id)" -ForegroundColor Red
          Write-Host "    Error: $deleteResult" -ForegroundColor Red
          Write-Host "    You may need to delete it manually via AWS Console or CLI:" -ForegroundColor Yellow
          $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
          Write-Host "    Command: aws connect delete-instance --instance-id $($instance.Id) --region $Region$__profilePart" -ForegroundColor Gray
        }
      }
      Write-Host "  Note: Amazon Connect instance deletion is asynchronous and may take several minutes to complete" -ForegroundColor Yellow
    } else {
      Write-Host "  [OK] No Amazon Connect instances found with alias: $instanceAlias" -ForegroundColor Green
    }
  } else {
    Write-Host "  Could not query Amazon Connect instances (may not have permissions or no instances exist)" -ForegroundColor Gray
    Write-Host "  Error output: $instancesJson" -ForegroundColor Gray
    $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
    Write-Host "  You can manually check with: aws connect list-instances --region $Region$__profilePart" -ForegroundColor Gray
  }
} catch {
  Write-Host "  Error checking/deleting Amazon Connect instances: $_" -ForegroundColor Red
}

Write-Host ""

# 7) Delete CloudWatch Log Groups
Write-Host "Checking for CloudWatch Log Groups containing: $stackPrefix" -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  # Build patterns to match log groups
  # Pattern 1: Direct prefix match (e.g., "connect-project-cdk-dev")
  # Pattern 2: AWS Connect pattern with dash (e.g., "/aws/connect/connect-project-cdk-dev/...")
  # Pattern 3: AWS Connect pattern with slash (e.g., "/aws/connect/connect-project-cdk/dev/...")
  $projectEnvSlash = "$Project/$Environment"
  $projectEnvDash = "$Project-$Environment"
  
  $matchingLogGroups = @()
  $nextToken = $null
  
  # Handle pagination - AWS describe-log-groups can return paginated results
  do {
    $cmdArgs = @("logs", "describe-log-groups", "--region", $Region, "--output", "json")
    
    if ($AwsProfile) {
      $cmdArgs += "--profile", $AwsProfile
    }
    
    if ($nextToken) {
      $cmdArgs += "--next-token", $nextToken
    }
    
    $logGroupsJson = & aws $cmdArgs 2>&1
    $awsExitCode = $LASTEXITCODE
    $ErrorActionPreference = $oldErrorAction
    
    if ($awsExitCode -eq 0 -and $logGroupsJson) {
      try {
        $logGroupsObj = $logGroupsJson | ConvertFrom-Json
      } catch {
        Write-Host "  Warning: Failed to parse log groups response: $_" -ForegroundColor Yellow
        $nextToken = $null
        continue
      }
      
      # Filter log groups that match any of our patterns
      foreach ($logGroup in $logGroupsObj.logGroups) {
        $logGroupName = $logGroup.logGroupName
        $shouldMatch = $false
        
        # Match patterns:
        # 1. Contains stack prefix anywhere (e.g., "connect-project-cdk-dev")
        # 2. Matches /aws/connect/{project}/{environment}/* (e.g., "/aws/connect/connect-project-cdk/dev/flows")
        # 3. Matches /aws/connect/{project}-{environment}/* (e.g., "/aws/connect/connect-project-cdk-dev/flows")
        if ($logGroupName -like "*$stackPrefix*" -or
            $logGroupName -like "/aws/connect/$projectEnvSlash/*" -or
            $logGroupName -like "/aws/connect/$projectEnvDash/*") {
          $shouldMatch = $true
        }
        
        if ($shouldMatch) {
          # Check if we've already added this log group (by name)
          $alreadyAdded = $false
          foreach ($existing in $matchingLogGroups) {
            if ($existing.logGroupName -eq $logGroupName) {
              $alreadyAdded = $true
              break
            }
          }
          if (-not $alreadyAdded) {
            $matchingLogGroups += $logGroup
          }
        }
      }
      
      # Check for next token for pagination
      $nextToken = $logGroupsObj.nextToken
    } else {
      $nextToken = $null
    }
  } while ($nextToken)
  
  $ErrorActionPreference = $oldErrorAction
  
  if ($matchingLogGroups.Count -gt 0) {
    Write-Host "  Found $($matchingLogGroups.Count) CloudWatch Log Group(s) to delete:" -ForegroundColor Yellow
    foreach ($logGroup in $matchingLogGroups) {
      $retentionInfo = if ($logGroup.retentionInDays) { "$($logGroup.retentionInDays) days" } else { "Never expire" }
      Write-Host "    - $($logGroup.logGroupName)" -ForegroundColor Yellow
      Write-Host "      Retention: $retentionInfo" -ForegroundColor Gray
      
      # Delete the log group with retry logic
      Write-Host "    Deleting log group $($logGroup.logGroupName)..." -ForegroundColor Yellow
      $deleteSuccess = $false
      $maxRetries = 3
      $retryCount = 0
      
      while (-not $deleteSuccess -and $retryCount -lt $maxRetries) {
        $oldErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        
        if ($AwsProfile) {
          $deleteLogResult = aws logs delete-log-group --log-group-name $logGroup.logGroupName --region $Region --profile $AwsProfile 2>&1
        } else {
          $deleteLogResult = aws logs delete-log-group --log-group-name $logGroup.logGroupName --region $Region 2>&1
        }
        
        $ErrorActionPreference = $oldErrorAction
        
        if ($LASTEXITCODE -eq 0) {
          Write-Host "    [OK] Log group $($logGroup.logGroupName) deleted successfully" -ForegroundColor Green
          $deleteSuccess = $true
        } else {
          $retryCount++
          if ($retryCount -lt $maxRetries) {
            Write-Host "    [RETRY $retryCount/$maxRetries] Retrying deletion..." -ForegroundColor Yellow
            Start-Sleep -Seconds 2
          } else {
            Write-Host "    [FAIL] Failed to delete log group $($logGroup.logGroupName) after $maxRetries attempts" -ForegroundColor Red
            Write-Host "    Error: $deleteLogResult" -ForegroundColor Red
            Write-Host "    You may need to delete it manually with:" -ForegroundColor Yellow
            $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
            Write-Host "    Command: aws logs delete-log-group --log-group-name $($logGroup.logGroupName) --region $Region$__profilePart" -ForegroundColor Gray
          }
        }
      }
    }
  } else {
    Write-Host "  [OK] No CloudWatch Log Groups found matching patterns for: $stackPrefix" -ForegroundColor Green
  }
} catch {
  Write-Host "  Error checking/deleting CloudWatch Log Groups: $_" -ForegroundColor Red
  $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
  Write-Host "  You can manually check with: aws logs describe-log-groups --region $Region$__profilePart" -ForegroundColor Gray
}

Write-Host ""

  # 7.5) Delete Lex V2 Bots, Exports and Imports
  Write-Host "Checking for Lex V2 bots with prefix: $stackPrefix" -ForegroundColor Cyan
  try {
    $oldErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"

    if ($AwsProfile) {
      $botsJson = aws lex-models-v2 list-bots --region $Region --profile $AwsProfile --max-results 1000 --output json 2>&1
    } else {
      $botsJson = aws lex-models-v2 list-bots --region $Region --max-results 1000 --output json 2>&1
    }

    $ErrorActionPreference = $oldErrorAction

    if ($LASTEXITCODE -eq 0 -and $botsJson) {
      $botsObj = $botsJson | ConvertFrom-Json
      $matchingBots = @()

      foreach ($bot in $botsObj.botSummaries) {
        if ($bot.botName -like "$stackPrefix*") {
          $matchingBots += $bot
        }
      }

      if ($matchingBots.Count -gt 0) {
        Write-Host "  Found $($matchingBots.Count) Lex V2 bot(s) to delete:" -ForegroundColor Yellow
        foreach ($bot in $matchingBots) {
          Write-Host "    - $($bot.botName) (Id: $($bot.botId))" -ForegroundColor Yellow

          # Delete related Exports
          try {
            if ($AwsProfile) {
              $exportsJson = aws lex-models-v2 list-exports --bot-id $bot.botId --region $Region --profile $AwsProfile --output json 2>&1
            } else {
              $exportsJson = aws lex-models-v2 list-exports --bot-id $bot.botId --region $Region --output json 2>&1
            }
            if ($LASTEXITCODE -eq 0 -and $exportsJson) {
              $exportsObj = $exportsJson | ConvertFrom-Json
              foreach ($exp in $exportsObj.exportSummaries) {
                Write-Host "      Deleting export $($exp.exportId) (Status: $($exp.exportStatus))..." -ForegroundColor Gray
                if ($AwsProfile) {
                  aws lex-models-v2 delete-export --export-id $exp.exportId --region $Region --profile $AwsProfile 2>&1 | Out-Null
                } else {
                  aws lex-models-v2 delete-export --export-id $exp.exportId --region $Region 2>&1 | Out-Null
                }
              }
            }
          } catch { }

          # Delete related Imports
          try {
            if ($AwsProfile) {
              $importsJson = aws lex-models-v2 list-imports --bot-id $bot.botId --region $Region --profile $AwsProfile --output json 2>&1
            } else {
              $importsJson = aws lex-models-v2 list-imports --bot-id $bot.botId --region $Region --output json 2>&1
            }
            if ($LASTEXITCODE -eq 0 -and $importsJson) {
              $importsObj = $importsJson | ConvertFrom-Json
              foreach ($imp in $importsObj.importSummaries) {
                Write-Host "      Deleting import $($imp.importId) (Status: $($imp.importStatus))..." -ForegroundColor Gray
                if ($AwsProfile) {
                  aws lex-models-v2 delete-import --import-id $imp.importId --region $Region --profile $AwsProfile 2>&1 | Out-Null
                } else {
                  aws lex-models-v2 delete-import --import-id $imp.importId --region $Region 2>&1 | Out-Null
                }
              }
            }
          } catch { }

          # Delete the Bot
          try {
            Write-Host "      Deleting bot $($bot.botId)..." -ForegroundColor Yellow
            if ($AwsProfile) {
              aws lex-models-v2 delete-bot --bot-id $bot.botId --region $Region --profile $AwsProfile 2>&1 | Out-Null
            } else {
              aws lex-models-v2 delete-bot --bot-id $bot.botId --region $Region 2>&1 | Out-Null
            }
          } catch {
            Write-Host "      [WARN] Failed to delete bot $($bot.botId): $_" -ForegroundColor Yellow
          }
        }
      } else {
        Write-Host "  [OK] No Lex V2 bots found with prefix: $stackPrefix" -ForegroundColor Green
      }
    } else {
      Write-Host "  Could not query Lex V2 bots (may not have permissions or no bots exist)" -ForegroundColor Gray
      Write-Host "  Error output: $botsJson" -ForegroundColor Gray
    }
  } catch {
    Write-Host "  Error checking/deleting Lex V2 bots: $_" -ForegroundColor Red
}

Write-Host "Retrying deletion of Lex V2 service-linked role after Lex cleanup..." -ForegroundColor Cyan
try {
  $lexSlrName = "AWSServiceRoleForLexV2Bots"
  if ($AwsProfile) {
    $probe = aws iam get-role --role-name $lexSlrName --output json --profile $AwsProfile 2>&1
  } else {
    $probe = aws iam get-role --role-name $lexSlrName --output json 2>&1
  }
  if ($LASTEXITCODE -eq 0 -and $probe) {
    Remove-ServiceLinkedRole -RoleName $lexSlrName -TimeoutSeconds 900
  }
} catch {
  Write-Host "  Warning: Lex V2 SLR retry deletion failed: $_" -ForegroundColor Yellow
}


# 8) Delete DynamoDB Tables
Write-Host "Checking for DynamoDB tables with prefix: $stackPrefix" -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  if ($AwsProfile) {
    $allTablesJson = aws dynamodb list-tables --region $Region --profile $AwsProfile --output json 2>&1
  } else {
    $allTablesJson = aws dynamodb list-tables --region $Region --output json 2>&1
  }
  
  $ErrorActionPreference = $oldErrorAction
  if ($LASTEXITCODE -eq 0 -and $allTablesJson) {
    $allTablesObj = $allTablesJson | ConvertFrom-Json
    $matchingTables = @()
    
    # Filter tables that start with the stack prefix pattern
    foreach ($tableName in $allTablesObj.TableNames) {
      if ($tableName -like "$stackPrefix*") {
        $matchingTables += $tableName
      }
    }
    
    if ($matchingTables.Count -gt 0) {
      Write-Host "  Found $($matchingTables.Count) DynamoDB table(s) to delete:" -ForegroundColor Yellow
      foreach ($tableName in $matchingTables) {
        Write-Host "    - $tableName" -ForegroundColor Yellow
        
        # Delete the DynamoDB table
        Write-Host "    Deleting table $tableName..." -ForegroundColor Yellow
        $oldErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        
        if ($AwsProfile) {
          $deleteTableResult = aws dynamodb delete-table --table-name $tableName --region $Region --profile $AwsProfile 2>&1
        } else {
          $deleteTableResult = aws dynamodb delete-table --table-name $tableName --region $Region 2>&1
        }
        
        $ErrorActionPreference = $oldErrorAction
        
        if ($LASTEXITCODE -eq 0) {
          Write-Host "    [OK] Table $tableName deletion initiated successfully" -ForegroundColor Green
          Write-Host "    Waiting for table deletion to complete..." -ForegroundColor Gray
          
          # Wait for table deletion to complete
          $ErrorActionPreference = "SilentlyContinue"
          if ($AwsProfile) {
            aws dynamodb wait table-not-exists --table-name $tableName --region $Region --profile $AwsProfile 2>&1 | Out-Null
          } else {
            aws dynamodb wait table-not-exists --table-name $tableName --region $Region 2>&1 | Out-Null
          }
          $ErrorActionPreference = $oldErrorAction
          Write-Host "    [OK] Table $tableName deleted successfully" -ForegroundColor Green
        } else {
          Write-Host "    [FAIL] Failed to delete table $tableName" -ForegroundColor Red
          Write-Host "    Error: $deleteTableResult" -ForegroundColor Red
          Write-Host "    You may need to delete it manually with:" -ForegroundColor Yellow
          $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
          Write-Host "    Command: aws dynamodb delete-table --table-name $tableName --region $Region$__profilePart" -ForegroundColor Gray
        }
      }
    } else {
      Write-Host "  [OK] No DynamoDB tables found with prefix: $stackPrefix" -ForegroundColor Green
    }
  } else {
    Write-Host "  Could not query DynamoDB tables (may not have permissions or no tables exist)" -ForegroundColor Gray
    if ($LASTEXITCODE -ne 0) {
      Write-Host "  Error output: $allTablesJson" -ForegroundColor Gray
    }
    $__profilePart = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "" } else { " --profile $AwsProfile" }
    Write-Host "  You can manually check with: aws dynamodb list-tables --region $Region$__profilePart" -ForegroundColor Gray
  }
} catch {
  Write-Host "  Error checking/deleting DynamoDB tables: $_" -ForegroundColor Red
}

Write-Host ""

# 9) Check and cleanup any remaining S3 buckets
Write-Host "Checking for remaining S3 buckets with prefix: $stackPrefix" -ForegroundColor Cyan
try {
  $cleanupScript = Join-Path $PSScriptRoot "cleanup-pipeline-buckets.ps1"
  if (Test-Path $cleanupScript) {
    Write-Host "Running bucket cleanup script..." -ForegroundColor Yellow
    $oldErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    
    try {
      & $cleanupScript -Project $Project -Environment $Environment -AwsProfile $AwsProfile -Region $Region -Force
      if ($LASTEXITCODE -eq 0) {
        Write-Host "Bucket cleanup completed successfully." -ForegroundColor Green
      } else {
        Write-Host "Bucket cleanup script exited with code $LASTEXITCODE (some buckets may have failed to delete)" -ForegroundColor Yellow
        Write-Host "Check the output above for details on which buckets failed." -ForegroundColor Yellow
        Write-Host "Note: Bucket deletion failures won't stop the overall cleanup process." -ForegroundColor Gray
        Write-Host "You can manually retry bucket cleanup later if needed." -ForegroundColor Gray
      }
    } catch {
      Write-Host "Error running bucket cleanup script: $_" -ForegroundColor Red
      Write-Host "Continuing with cleanup of other resources..." -ForegroundColor Yellow
      Write-Host "You can manually run the cleanup script later:" -ForegroundColor Yellow
      Write-Host "  .\scripts\cleanup-pipeline-buckets.ps1 -Project $Project -Environment $Environment -AwsProfile $AwsProfile -Region $Region -Force" -ForegroundColor Gray
    } finally {
      $ErrorActionPreference = $oldErrorAction
    }
  } else {
    Write-Host "  Warning: cleanup-pipeline-buckets.ps1 not found at $cleanupScript" -ForegroundColor Yellow
    Write-Host "  Skipping bucket cleanup check." -ForegroundColor Gray
  }
  
  # Delete explicit faqs buckets: 'faqs' and "$Project-$Environment-faqs"
  function Invoke-DeleteBatch {
    param([string]$BucketName,[array]$Batch)
    $deleteRequest = @{ Objects = $Batch }
    $json = $deleteRequest | ConvertTo-Json -Compress -Depth 10
    $tmp = [System.IO.Path]::GetTempFileName()
    try {
      $utf8NoBom = New-Object System.Text.UTF8Encoding $false
      [System.IO.File]::WriteAllText($tmp, $json, $utf8NoBom)
      $fileUri = "file://$tmp"
      & aws s3api delete-objects --bucket $BucketName --delete $fileUri --region $Region 2>&1 | Out-Null
    } finally { if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue } }
  }

  function Remove-BucketByName {
    param([string]$BucketName)
    Write-Host "Checking bucket: $BucketName" -ForegroundColor Yellow
    $oldEA = $ErrorActionPreference; $ErrorActionPreference = "SilentlyContinue"
    aws s3api head-bucket --bucket $BucketName --region $Region 2>&1 | Out-Null
    $ErrorActionPreference = $oldEA
    if ($LASTEXITCODE -ne 0) { Write-Host "  Not found." -ForegroundColor Gray; return }

    Write-Host "  Emptying bucket versions and delete markers..." -ForegroundColor Yellow
    $hasMore = $true; $keyMarker = $null; $verMarker = $null
    while ($hasMore) {
      $awsCmd = @("s3api","list-object-versions","--bucket",$BucketName,"--region",$Region,"--output","json")
      if ($AwsProfile) { $awsCmd += @("--profile", $AwsProfile) }
      if ($keyMarker) { $awsCmd += @("--key-marker", $keyMarker) }
      if ($verMarker) { $awsCmd += @("--version-id-marker", $verMarker) }
      $resp = & aws $awsCmd 2>&1; if ($LASTEXITCODE -ne 0) { break }
      $obj = $resp | ConvertFrom-Json
      $batch = @()
      if ($obj.DeleteMarkers) { foreach ($m in $obj.DeleteMarkers) { $batch += @{ Key=$m.Key; VersionId=$m.VersionId } } }
      if ($obj.Versions) { foreach ($v in $obj.Versions) { $batch += @{ Key=$v.Key; VersionId=$v.VersionId } } }
      for ($i=0; $i -lt $batch.Count; $i+=1000) { Invoke-DeleteBatch -BucketName $BucketName -Batch $batch[$i..([Math]::Min($i+999,$batch.Count-1))] }
      $hasMore = $obj.IsTruncated
      if ($hasMore) { $keyMarker = $obj.NextKeyMarker; $verMarker = $obj.NextVersionIdMarker }
    }

    Write-Host "  Deleting bucket $BucketName..." -ForegroundColor Yellow
    & aws s3api delete-bucket --bucket $BucketName --region $Region 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { Write-Host "  [OK] Deleted $BucketName" -ForegroundColor Green } else { Write-Host "  [FAIL] Could not delete $BucketName" -ForegroundColor Red }
  }

  # Explicit project buckets
  $explicitBuckets = @("$Project-$Environment-faqs")
  foreach ($b in $explicitBuckets) { Remove-BucketByName -BucketName $b }

  # Attempt to delete artifacts bucket created by Core stack (name stored in SSM)
  try {
    $paramName = "/connect/$Project/$Environment/artifacts/bucket"
    $oldEA = $ErrorActionPreference; $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $paramJson = aws ssm get-parameter --name $paramName --with-decryption --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $paramJson = aws ssm get-parameter --name $paramName --with-decryption --region $Region --output json 2>&1
    }
    $ErrorActionPreference = $oldEA
    if ($LASTEXITCODE -eq 0 -and $paramJson) {
      $paramObj = Safe-FromJson -Json $paramJson
      $artifactsBucketName = $paramObj.Parameter.Value
      if ($artifactsBucketName -and $artifactsBucketName -like "$Project-$Environment-artifacts-*") {
        Write-Host "Attempting to remove artifacts bucket: $artifactsBucketName" -ForegroundColor Yellow
        Remove-BucketByName -BucketName $artifactsBucketName
      }
    }
  } catch { Write-Host "  Warning: Could not resolve artifacts bucket from SSM: $_" -ForegroundColor Yellow }
} catch {
  Write-Host "  Error running bucket cleanup script: $_" -ForegroundColor Red
  Write-Host "  Continuing with cleanup of other resources..." -ForegroundColor Yellow
}

Write-Host ""

# Re-check stacks after S3 cleanup (buckets may have blocked earlier deletions)
Write-Host "Rechecking for any stacks remaining after S3 cleanup..." -ForegroundColor Cyan
$remainingAfterBuckets = Get-CloudFormationStacksByPrefix -Prefix $stackPrefix
if ($remainingAfterBuckets.Count -gt 0) {
  Write-Host "Found $($remainingAfterBuckets.Count) stack(s) remaining; retrying deletion..." -ForegroundColor Yellow
  foreach ($stackName in $remainingAfterBuckets) {
    Remove-CFNStack -Name $stackName
  }
}

# 9.5) Cleanup SSM Parameter Store entries under /connect/{project}/{environment}
Write-Host "Cleaning up SSM Parameters under: /connect/$Project/$Environment" -ForegroundColor Cyan
try {
  $pathPrefix = "/connect/$Project/$Environment"
  $nextToken = $null
  do {
    $args = @("ssm","get-parameters-by-path","--path",$pathPrefix,"--with-decryption","--recursive","--max-results","10","--region",$Region,"--output","json")
    if ($AwsProfile) { $args += @("--profile",$AwsProfile) }
    if ($nextToken) { $args += @("--next-token",$nextToken) }
    $resp = & aws $args 2>&1
    if ($LASTEXITCODE -ne 0 -or -not $resp) { break }
    $obj = $resp | ConvertFrom-Json
    foreach ($p in $obj.Parameters) {
      try {
        if ($AwsProfile) {
          aws ssm delete-parameter --name $p.Name --region $Region --profile $AwsProfile 2>&1 | Out-Null
        } else {
          aws ssm delete-parameter --name $p.Name --region $Region 2>&1 | Out-Null
        }
        Write-Host "  Deleted SSM parameter: $($p.Name)" -ForegroundColor Gray
      } catch {
        Write-Host "  Warning: Failed to delete SSM parameter $($p.Name): $_" -ForegroundColor Yellow
      }
    }
    $nextToken = $obj.NextToken
  } while ($nextToken)
} catch {
  Write-Host "  Warning: SSM cleanup encountered an error: $_" -ForegroundColor Yellow
}

# Final cleanup: delete AWSServiceRoleForLexV2Botssrl role if present (tolerate not-found/in-use)
try {
  $finalCandidates = @("AWSServiceRoleForLexV2Bots","AWSServiceRoleForLexV2Botssrl")
  foreach ($finalRole in $finalCandidates) {
    $oldEA = $ErrorActionPreference; $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $probe = aws iam get-role --role-name $finalRole --output json --profile $AwsProfile 2>&1
    } else {
      $probe = aws iam get-role --role-name $finalRole --output json 2>&1
    }
    $probeExit = $LASTEXITCODE
    $ErrorActionPreference = $oldEA

    if ($probeExit -ne 0 -or -not $probe) {
      Write-Host "IAM role $finalRole not found (nothing to do)." -ForegroundColor Gray
      continue
    }

    $isSlr = $false
    try { $obj = Safe-FromJson -Json $probe; if ($obj -and $obj.Role.Path -like "/aws-service-role/*") { $isSlr = $true } } catch { $isSlr = $false }

    if ($isSlr) {
      Write-Host "Deleting service-linked role: $finalRole (end-of-script cleanup)" -ForegroundColor Yellow
      try { Remove-ServiceLinkedRole -RoleName $finalRole -TimeoutSeconds 600 } catch { Write-Host "  Warning: Could not delete $finalRole (may be in use): $_" -ForegroundColor Yellow }
    } else {
      Write-Host "Deleting IAM role: $finalRole (end-of-script cleanup)" -ForegroundColor Yellow
      try { Remove-RoleCompletely -RoleName $finalRole } catch { Write-Host "  Warning: Could not delete ${finalRole}: $_" -ForegroundColor Yellow }
    }
  }
} catch {
  Write-Host "Warning: Final cleanup encountered an error: $_" -ForegroundColor Yellow
}

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Teardown completed." -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
