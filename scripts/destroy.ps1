# Accept optional CLI overrides but default to the configuration block below.
param(
  [string[]]$Projects = $null,
  [string]$Project = $null,
  [string]$Environment = $null,
  [string]$Region = $null,
  [string]$Account = $null,
  [Alias('Profile')][string]$AwsProfile = $null,
  [switch]$RemoveBootstrap,
  [switch]$DeleteConnectFirst,
  [switch]$RemoveServiceLinkedRoles
)

# ------------------------------
# USER-CONFIGURABLE SETTINGS
# ------------------------------
$ConfigProjects = @("ofos.aws","oft.aws","ocio.aws")
$ConfigEnvironment = "dev"
$ConfigRegion = "us-east-1"
$ConfigAccount = "739275482231"
$ConfigAwsProfile = "caliso"
$ConfigRemoveBootstrap = $false
$ConfigDeleteConnectFirst = $false
$ConfigRemoveSlr = $false

$ErrorActionPreference = "Stop"

# Normalize configuration values
$ProjectsSource = @()
if ($Projects -and $Projects.Count -gt 0) {
  $ProjectsSource = $Projects
} elseif (-not [string]::IsNullOrWhiteSpace($Project)) {
  $ProjectsSource = @($Project)
} else {
  $ProjectsSource = $ConfigProjects
}

$Projects = @()
foreach ($entry in $ProjectsSource) {
  if ([string]::IsNullOrWhiteSpace($entry)) { continue }
  $Projects += ($entry -split ",")
}
$Projects = $Projects | ForEach-Object { $_.Trim() } | Where-Object { $_ }
if ($Projects.Count -eq 0) {
  Write-Host "Error: Set at least one project in `$ConfigProjects at the top of the script." -ForegroundColor Red
  exit 1
}

$Environment = if (-not [string]::IsNullOrWhiteSpace($Environment)) { $Environment } else { $ConfigEnvironment }
if ([string]::IsNullOrWhiteSpace($Environment)) {
  Write-Host "Error: Set `$ConfigEnvironment (environment name) at the top of the script." -ForegroundColor Red
  exit 1
}

$Region = if (-not [string]::IsNullOrWhiteSpace($Region)) { $Region } else { $ConfigRegion }
if ([string]::IsNullOrWhiteSpace($Region)) {
  Write-Host "Error: Set `$ConfigRegion (AWS region) at the top of the script." -ForegroundColor Red
  exit 1
}

$Account = if (-not [string]::IsNullOrWhiteSpace($Account)) { $Account } else { $ConfigAccount }
if ([string]::IsNullOrWhiteSpace($Account)) {
  Write-Host "Error: Set `$ConfigAccount (AWS account ID) at the top of the script." -ForegroundColor Red
  exit 1
}

$AwsProfile = if (-not [string]::IsNullOrWhiteSpace($AwsProfile)) { $AwsProfile } else { $ConfigAwsProfile }
$AwsProfile = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { $null } else { $AwsProfile.Trim() }
if ($AwsProfile -and $AwsProfile.StartsWith("-")) {
  Write-Host "Warning: Ignoring invalid AWS profile value '$AwsProfile'. Update `$ConfigAwsProfile if needed." -ForegroundColor Yellow
  $AwsProfile = $null
}

if (-not $PSBoundParameters.ContainsKey('RemoveBootstrap')) { $RemoveBootstrap = [bool]$ConfigRemoveBootstrap }
if (-not $PSBoundParameters.ContainsKey('DeleteConnectFirst')) { $DeleteConnectFirst = [bool]$ConfigDeleteConnectFirst }
if (-not $PSBoundParameters.ContainsKey('RemoveServiceLinkedRoles')) { $RemoveServiceLinkedRoles = [bool]$ConfigRemoveSlr }

# If multiple projects were requested, invoke this script once per project sequentially
if ($Projects.Count -gt 1) {
  Write-Host "Destroying $($Projects.Count) projects sequentially for environment '$Environment'..." -ForegroundColor Cyan
  $projectWarnings = @()
  foreach ($proj in $Projects) {
    Write-Host ""
    Write-Host "===============================" -ForegroundColor Cyan
    Write-Host "Destroying project: $proj" -ForegroundColor Cyan
    Write-Host "===============================" -ForegroundColor Cyan
    $childParams = @{
      Project = $proj
      Environment = $Environment
      Region = $Region
      Account = $Account
    }
    if (-not [string]::IsNullOrWhiteSpace($AwsProfile)) { $childParams.AwsProfile = $AwsProfile }
    if ($PSBoundParameters.ContainsKey('RemoveBootstrap')) { $childParams.RemoveBootstrap = [bool]$RemoveBootstrap }
    if ($PSBoundParameters.ContainsKey('DeleteConnectFirst')) { $childParams.DeleteConnectFirst = [bool]$DeleteConnectFirst }
    try {
      & $PSCommandPath @childParams
    } catch {
      Write-Host "Destroy script encountered a fatal error for project '$proj'. Aborting remaining projects." -ForegroundColor Red
      throw
    }
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
      Write-Host "  Project '$proj' completed with non-zero CLI exit code $exitCode (continuing with remaining projects)." -ForegroundColor Yellow
      $projectWarnings += [PSCustomObject]@{ Project = $proj; ExitCode = $exitCode }
      $LASTEXITCODE = 0
    }
  }
  Write-Host ""
  if ($projectWarnings.Count -gt 0) {
    Write-Host "All requested projects processed, but some completed with warnings:" -ForegroundColor Yellow
    foreach ($warn in $projectWarnings) {
      Write-Host ("  - {0} (exit code {1})" -f $warn.Project, $warn.ExitCode) -ForegroundColor Yellow
    }
  } else {
    Write-Host "All requested projects destroyed successfully." -ForegroundColor Green
  }
  return
}

$Project = $Projects[0]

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

# Compute the Amazon Connect service-linked role name created by the CDK stack
function Get-ConnectServiceLinkedRoleName {
  param(
    [string]$Project,
    [string]$Environment,
    [string]$AccountId,
    [string]$Suffix
  )
  $baseName = "AWSServiceRoleForAmazonConnect"
  $delimiter = "_"
  $maxRoleLength = 64
  $suffixLimit = $maxRoleLength - $baseName.Length - $delimiter.Length
  if ($suffixLimit -lt 1) { return $baseName }

  $rawCandidate = if (-not [string]::IsNullOrWhiteSpace($Suffix)) {
    $Suffix
  } else {
    ("{0}-{1}" -f $Project, $Environment)
  }
  $candidate = if ($rawCandidate) { $rawCandidate.Trim() } else { "" }
  $candidate = $candidate.Trim("-_")
  $sanitized = [System.Text.RegularExpressions.Regex]::Replace($candidate, "[^A-Za-z0-9-_]", "")
  if ([string]::IsNullOrWhiteSpace($sanitized)) { $sanitized = $AccountId }
  if ($suffixLimit -gt 0 -and $sanitized.Length -gt $suffixLimit) {
    $sanitized = $sanitized.Substring(0, $suffixLimit)
  }
  if ([string]::IsNullOrWhiteSpace($sanitized)) { $sanitized = $AccountId }
  return "$baseName$delimiter$sanitized"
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
        if (Test-ResourceMatch -Value $ipName -Prefixes $resourcePrefixes -StartsWith) {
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
  param([string[]]$Prefix)
  $bots = @()
  $prefixes = $Prefix | Where-Object { $_ }
  if ($prefixes.Count -eq 0) { return $bots }
  try {
    if ($AwsProfile) {
      $botsJson = aws lex-models-v2 list-bots --max-results 1000 --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $botsJson = aws lex-models-v2 list-bots --max-results 1000 --region $Region --output json 2>&1
    }
    if ($LASTEXITCODE -eq 0 -and $botsJson) {
      $obj = $botsJson | ConvertFrom-Json
      foreach ($b in $obj.botSummaries) {
        foreach ($pref in $prefixes) {
          if ($b.botName -like "$pref*") {
            $bots += $b
            break
          }
        }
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
function Get-StackSafeComponent {
  param([string]$Value)
  if ([string]::IsNullOrWhiteSpace($Value)) { return "stack" }
  $safe = $Value -replace "[^A-Za-z0-9-]", "-"
  $safe = $safe -replace "-{2,}", "-"
  $safe = $safe.Trim("-")
  if ([string]::IsNullOrWhiteSpace($safe)) { $safe = "stack" }
  if (-not (($safe.Substring(0,1)) -match "[A-Za-z]")) {
    $safe = "s$safe"
  }
  return $safe
}

function Test-ResourceMatch {
  param(
    [string]$Value,
    [string[]]$Prefixes,
    [switch]$StartsWith
  )
  foreach ($prefix in $Prefixes) {
    if (-not $prefix) { continue }
    if ($StartsWith) {
      if ($Value -like "$prefix*") { return $true }
    } else {
      if ($Value -like "*$prefix*") { return $true }
    }
  }
  return $false
}

$stackProjectId = Get-StackSafeComponent -Value $Project
$stackPrefix = "$stackProjectId-$Environment"
$legacyStackPrefix = "$Project-$Environment"
$resourcePrefixes = @($stackPrefix)
if ($legacyStackPrefix -ne $stackPrefix) { $resourcePrefixes += $legacyStackPrefix }
$pipelineStackName = "$stackPrefix-pipeline"
$instanceAlias = $legacyStackPrefix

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

    # Optional: proactively delete the Connect instance before deleting the queues stack
    if ($DeleteConnectFirst -and $Name -like "*queues*") {
      Write-Host "  DeleteConnectFirst is set and this is a queues stack; attempting to delete Amazon Connect instance first..." -ForegroundColor Yellow
      try {
        $instanceId = $null
        $ErrorActionPreference = "SilentlyContinue"
        if ($AwsProfile) {
          $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
        } else {
          $instancesJson = aws connect list-instances --region $Region --output json 2>&1
        }
        $ErrorActionPreference = $oldErrorAction
        if ($LASTEXITCODE -eq 0 -and $instancesJson) {
          $instancesObj = $instancesJson | ConvertFrom-Json
          foreach ($instance in $instancesObj.InstanceSummaryList) {
            if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
              $instanceId = $instance.Id
              break
            }
          }
        }
        if ($instanceId) {
          Write-Host "  Deleting Amazon Connect instance $instanceId prior to stack deletion..." -ForegroundColor Yellow
          $ErrorActionPreference = "SilentlyContinue"
          if ($AwsProfile) {
            aws connect delete-instance --instance-id $instanceId --region $Region --profile $AwsProfile 2>&1 | Out-Null
          } else {
            aws connect delete-instance --instance-id $instanceId --region $Region 2>&1 | Out-Null
          }
          $ErrorActionPreference = $oldErrorAction
          # Small delay to allow deletion to start
          Start-Sleep -Seconds 5
        } else {
          Write-Host "  Warning: No Amazon Connect instance found with alias $instanceAlias" -ForegroundColor Yellow
        }
      } catch {
        Write-Host "  Warning: Failed to delete Amazon Connect instance prior to stack deletion: $_" -ForegroundColor Yellow
      }
    }
    
    # If stack is in DELETE_FAILED state, check if it's due to Connect resources
    if ($stackStatus -eq "DELETE_FAILED") {
      Write-Host "  Stack is in DELETE_FAILED state. Checking for Connect resource dependencies..." -ForegroundColor Yellow
      
      # Check if this is a queues stack that failed due to queue dependencies
      if ($Name -like "*queues*") {
        Write-Host "  This appears to be a queues stack. Ensuring Connect resources are cleaned up..." -ForegroundColor Yellow
        
        # Re-run Connect resource cleanup to ensure queues can be deleted
        $instanceId = $null
        $ErrorActionPreference = "SilentlyContinue"
        if ($AwsProfile) {
          $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
        } else {
          $instancesJson = aws connect list-instances --region $Region --output json 2>&1
        }
        $ErrorActionPreference = $oldErrorAction
        
        if ($LASTEXITCODE -eq 0 -and $instancesJson) {
          $instancesObj = $instancesJson | ConvertFrom-Json
          foreach ($instance in $instancesObj.InstanceSummaryList) {
            if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
              $instanceId = $instance.Id
              break
            }
          }
        }
        
        if ($instanceId) {
          Write-Host "  Cleaning up routing profiles and quick connects to unblock queue deletion..." -ForegroundColor Yellow
          # Quick cleanup of routing profiles and quick connects
          $ErrorActionPreference = "SilentlyContinue"
          if ($AwsProfile) {
            $rpJson = aws connect list-routing-profiles --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
            $qcJson = aws connect list-quick-connects --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
          } else {
            $rpJson = aws connect list-routing-profiles --instance-id $instanceId --region $Region --output json 2>&1
            $qcJson = aws connect list-quick-connects --instance-id $instanceId --region $Region --output json 2>&1
          }
          $ErrorActionPreference = $oldErrorAction
          
          # Delete routing profiles
          if ($LASTEXITCODE -eq 0 -and $rpJson) {
            $rpObj = $rpJson | ConvertFrom-Json
            if ($rpObj.RoutingProfileSummaryList) {
              foreach ($rp in $rpObj.RoutingProfileSummaryList) {
                $rpId = $rp.RoutingProfileId
                if ($rpId -match "^arn:") {
                  $parts = $rpId -split '/'
                  $rpId = $parts[-1]
                }
                Write-Host "    Deleting routing profile: $rpId" -ForegroundColor Gray
                $ErrorActionPreference = "SilentlyContinue"
                if ($AwsProfile) {
                  aws connect delete-routing-profile --instance-id $instanceId --routing-profile-id $rpId --region $Region --profile $AwsProfile 2>&1 | Out-Null
                } else {
                  aws connect delete-routing-profile --instance-id $instanceId --routing-profile-id $rpId --region $Region 2>&1 | Out-Null
                }
                $ErrorActionPreference = $oldErrorAction
              }
            }
          }
          
          # Delete quick connects
          if ($LASTEXITCODE -eq 0 -and $qcJson) {
            $qcObj = $qcJson | ConvertFrom-Json
            if ($qcObj.QuickConnectSummaryList) {
              foreach ($qc in $qcObj.QuickConnectSummaryList) {
                $qcId = $qc.QuickConnectId
                if ($qcId -match "^arn:") {
                  $parts = $qcId -split '/'
                  $qcId = $parts[-1]
                }
                Write-Host "    Deleting quick connect: $qcId" -ForegroundColor Gray
                $ErrorActionPreference = "SilentlyContinue"
                if ($AwsProfile) {
                  aws connect delete-quick-connect --instance-id $instanceId --quick-connect-id $qcId --region $Region --profile $AwsProfile 2>&1 | Out-Null
                } else {
                  aws connect delete-quick-connect --instance-id $instanceId --quick-connect-id $qcId --region $Region 2>&1 | Out-Null
                }
                $ErrorActionPreference = $oldErrorAction
              }
            }
          }
          
          Write-Host "  Waiting 10 seconds for deletions to propagate..." -ForegroundColor Gray
          Start-Sleep -Seconds 10
        }
      }
      
      Write-Host "  Retrying stack deletion..." -ForegroundColor Yellow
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

# 3.0) Delete Amazon Connect instance FIRST (requested)
Write-Host "Deleting Amazon Connect instance FIRST (if present): $instanceAlias" -ForegroundColor Cyan
try {
  $oldEA = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  if ($AwsProfile) {
    $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
  } else {
    $instancesJson = aws connect list-instances --region $Region --output json 2>&1
  }
  $ErrorActionPreference = $oldEA
  if ($LASTEXITCODE -eq 0 -and $instancesJson) {
    $instancesObj = $instancesJson | ConvertFrom-Json
    foreach ($instance in $instancesObj.InstanceSummaryList) {
      if ($instance.InstanceAlias -eq $instanceAlias) {
        Write-Host "  Deleting Connect instance: $($instance.Id) (alias: $($instance.InstanceAlias))" -ForegroundColor Yellow
        $oldEA2 = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        if ($AwsProfile) {
          aws connect delete-instance --instance-id $instance.Id --region $Region --profile $AwsProfile 2>&1 | Out-Null
        } else {
          aws connect delete-instance --instance-id $instance.Id --region $Region 2>&1 | Out-Null
        }
        $ErrorActionPreference = $oldEA2
      }
    }
  } else {
    Write-Host "  Could not query Amazon Connect instances (continuing)" -ForegroundColor Gray
  }
} catch {
  Write-Host "  Warning: Failed to initiate Connect instance deletion: $_" -ForegroundColor Yellow
}

# 3.1) Early CloudWatch Log Group cleanup for project-env
Write-Host "Early cleanup: Deleting CloudWatch Log Groups for $stackPrefix" -ForegroundColor Cyan
try {
  $projectEnvSlash = "$Project/$Environment"
  $projectEnvDash = "$Project-$Environment"
  $matching = @()
  $nextToken = $null
  do {
    $cmd = @("logs","describe-log-groups","--region",$Region,"--output","json")
    if ($AwsProfile) { $cmd += @("--profile",$AwsProfile) }
    if ($nextToken) { $cmd += @("--next-token",$nextToken) }
    $resp = & aws $cmd 2>&1
    if ($LASTEXITCODE -ne 0 -or -not $resp) { break }
    try {
      $obj = $resp | ConvertFrom-Json
      foreach ($lg in $obj.logGroups) {
        $name = $lg.logGroupName
        if (
          (Test-ResourceMatch -Value $name -Prefixes $resourcePrefixes) -or
          ($name -like "/aws/connect/$projectEnvSlash/*") -or
          ($name -like "/aws/connect/$projectEnvDash/*") -or
          ($name -like "/aws/lambda/$projectEnvDash-*") -or
          ($name -like "/aws/lambda/$projectEnvDash-*/*")
        ) {
          $matching += $name
        }
      }
      $nextToken = $obj.nextToken
    } catch { $nextToken = $null }
  } while ($nextToken)
  $matching = $matching | Select-Object -Unique
  if ($matching.Count -gt 0) {
    Write-Host "  Found $($matching.Count) log group(s) to delete" -ForegroundColor Yellow
    foreach ($lgName in $matching) {
      Write-Host "    Deleting log group: $lgName" -ForegroundColor Gray
      $oldEA = $ErrorActionPreference
      $ErrorActionPreference = "SilentlyContinue"
      $del = @("logs","delete-log-group","--log-group-name",$lgName,"--region",$Region)
      if ($AwsProfile) { $del += @("--profile",$AwsProfile) }
      & aws $del 2>&1 | Out-Null
      $ErrorActionPreference = $oldEA
    }
  } else {
    Write-Host "  No matching log groups found." -ForegroundColor Gray
  }
} catch {
  Write-Host "  Warning: Early CloudWatch cleanup failed: $_" -ForegroundColor Yellow
}

# 3.2) Early S3 bucket cleanup for project-env
Write-Host "Early cleanup: Removing S3 buckets with prefix: $stackPrefix" -ForegroundColor Cyan
try {
  $buckets = @()
  $oldEA = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  $listCmd = @("s3api","list-buckets","--output","json")
  if ($AwsProfile) { $listCmd += @("--profile",$AwsProfile) }
  $bucketsJson = & aws $listCmd 2>&1
  $ErrorActionPreference = $oldEA
  if ($LASTEXITCODE -eq 0 -and $bucketsJson) {
    $obj = $bucketsJson | ConvertFrom-Json
    foreach ($b in $obj.Buckets) {
      if (Test-ResourceMatch -Value $b.Name -Prefixes $resourcePrefixes -StartsWith) { $buckets += $b.Name }
    }
  }
  $buckets = $buckets | Select-Object -Unique
  if ($buckets.Count -gt 0) {
    Write-Host "  Found $($buckets.Count) bucket(s) to remove" -ForegroundColor Yellow
    foreach ($bn in $buckets) {
      Write-Host "    Removing bucket: $bn" -ForegroundColor Gray
      $oldEA = $ErrorActionPreference
      $ErrorActionPreference = "SilentlyContinue"
      # Force remove (empties then deletes)
      $rb = @("s3","rb","s3://$bn","--force","--region",$Region)
      if ($AwsProfile) { $rb += @("--profile",$AwsProfile) }
      & aws $rb 2>&1 | Out-Null
      if ($LASTEXITCODE -ne 0) {
        # Fallback to delete-bucket in case it's already empty or rb failed
        $del = @("s3api","delete-bucket","--bucket",$bn,"--region",$Region)
        if ($AwsProfile) { $del += @("--profile",$AwsProfile) }
        & aws $del 2>&1 | Out-Null
      }
      $ErrorActionPreference = $oldEA
    }
  } else {
    Write-Host "  No matching buckets found." -ForegroundColor Gray
  }
} catch {
  Write-Host "  Warning: Early S3 cleanup failed: $_" -ForegroundColor Yellow
}

# 3.5) Pre-clean Lex V2 bots to avoid CFN delete failures when bots are Importing
Write-Host "Pre-cleaning Lex V2 bots matching prefix: $stackPrefix" -ForegroundColor Cyan
try {
  $bots = Get-LexBotsByPrefix -Prefix $resourcePrefixes
  if ($bots.Count -gt 0) {
    Write-Host "  Found $($bots.Count) Lex bot(s) to remove before stack deletion" -ForegroundColor Yellow
    foreach ($b in $bots) { Remove-LexBot -BotId $b.botId -BotName $b.botName }
  } else {
    Write-Host "  No Lex bots found for prefix: $stackPrefix" -ForegroundColor Gray
  }
} catch { Write-Host "  Error during Lex bot pre-clean: $_" -ForegroundColor Red }

# 3.6) Pre-clean Amazon Connect resources BEFORE stack deletion
# This is critical: Connect resources (queues, routing profiles, etc.) must be manually deleted
# BEFORE CloudFormation tries to delete them, otherwise deletion will fail due to dependencies.
Write-Host "Pre-cleaning Amazon Connect resources (must be done before stack deletion)" -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  # First, find the Connect instance ID
  $instanceId = $null
  if ($AwsProfile) {
    $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
  } else {
    $instancesJson = aws connect list-instances --region $Region --output json 2>&1
  }
  
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $instancesJson) {
    $instancesObj = $instancesJson | ConvertFrom-Json
    foreach ($instance in $instancesObj.InstanceSummaryList) {
      if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
        $instanceId = $instance.Id
        break
      }
    }
  }
  
  if ($instanceId) {
    Write-Host "  Found Connect instance: $instanceId. Cleaning up resources in dependency order..." -ForegroundColor Yellow
    
    # Helper function to list and delete Connect resources
    function Remove-ConnectResources {
      param(
        [string]$ResourceType,
        [string[]]$ListArgs,
        [string[]]$DeleteArgsTemplate,
        [string]$IdProperty = "Id",
        [string]$CliIdParam,
        [string]$NameField = $null,
        [string]$ListResponseField = $null
      )
      $ErrorActionPreference = "SilentlyContinue"
      $fullListArgs = $ListArgs + @("--instance-id", $instanceId, "--region", $Region, "--output", "json")
      if ($AwsProfile) { $fullListArgs += @("--profile", $AwsProfile) }
      $listResult = & aws $fullListArgs 2>&1
      $ErrorActionPreference = $oldErrorAction
      
      if ($LASTEXITCODE -eq 0 -and $listResult) {
        try {
          $resources = $listResult | ConvertFrom-Json
          $resourceList = @()
          
          # Determine which field contains the resource list
          if ($ListResponseField) {
            $resourceList = $resources.$ListResponseField
          } else {
            # Try common field names
            if ($resources.ContactFlowSummaryList) { $resourceList = $resources.ContactFlowSummaryList }
            elseif ($resources.ContactFlowModuleSummaryList) { $resourceList = $resources.ContactFlowModuleSummaryList }
            elseif ($resources.RoutingProfileSummaryList) { $resourceList = $resources.RoutingProfileSummaryList }
            elseif ($resources.QueueSummaryList) { $resourceList = $resources.QueueSummaryList }
            elseif ($resources.HoursOfOperationSummaryList) { $resourceList = $resources.HoursOfOperationSummaryList }
            elseif ($resources.PromptSummaryList) { $resourceList = $resources.PromptSummaryList }
            elseif ($resources.QuickConnectSummaryList) { $resourceList = $resources.QuickConnectSummaryList }
            elseif ($resources.SummaryList) { $resourceList = $resources.SummaryList }
          }
          
          if ($resourceList -and $resourceList.Count -gt 0) {
            Write-Host "    Found $($resourceList.Count) $ResourceType resource(s) to delete" -ForegroundColor Yellow
            foreach ($resource in $resourceList) {
              $resourceId = $resource.$IdProperty
              $resourceName = if ($NameField -and $resource.$NameField) { $resource.$NameField } else { $resourceId }
              
              # Extract ID from ARN if needed
              if ($resourceId -match "^arn:") {
                $parts = $resourceId -split '/'
                $resourceId = $parts[-1]
              }
              
              Write-Host "      Deleting $ResourceType : $resourceName ($resourceId)..." -ForegroundColor Gray
              
              $ErrorActionPreference = "SilentlyContinue"
              $deleteArgs = $DeleteArgsTemplate + @("--instance-id", $instanceId, "--region", $Region, $CliIdParam, $resourceId)
              if ($AwsProfile) { $deleteArgs += @("--profile", $AwsProfile) }
              $deleteResult = & aws $deleteArgs 2>&1
              $ErrorActionPreference = $oldErrorAction
              
              if ($LASTEXITCODE -ne 0 -and $deleteResult -notmatch "NotFound|does not exist|ResourceNotFoundException") {
                Write-Host "        Warning: Failed to delete $ResourceType $resourceName : $deleteResult" -ForegroundColor DarkYellow
              } else {
                Write-Host "        [OK] Deleted $ResourceType : $resourceName" -ForegroundColor DarkGreen
              }
            }
          } else {
            Write-Host "    No $ResourceType resources found" -ForegroundColor Gray
          }
        } catch {
          Write-Host "    Warning: Error processing $ResourceType : $_" -ForegroundColor DarkYellow
        }
      } elseif ($LASTEXITCODE -ne 0 -and $listResult -notmatch "NotFound|does not exist") {
        Write-Host "    Warning: Could not list $ResourceType resources: $listResult" -ForegroundColor DarkYellow
      }
    }
    
    # Delete in correct dependency order with verification:
    # 1. Contact Flows (including customer queue flows)
    Write-Host "  Step 1: Deleting Contact Flows..." -ForegroundColor Cyan
    Remove-ConnectResources -ResourceType "Contact Flow" -ListArgs @("connect","list-contact-flows") -DeleteArgsTemplate @("connect","delete-contact-flow") -IdProperty "Id" -CliIdParam "--contact-flow-id" -NameField "Name" -ListResponseField "ContactFlowSummaryList"
    
    # 2. Contact Flow Modules
    Write-Host "  Step 2: Deleting Contact Flow Modules..." -ForegroundColor Cyan
    Remove-ConnectResources -ResourceType "Contact Flow Module" -ListArgs @("connect","list-contact-flow-modules") -DeleteArgsTemplate @("connect","delete-contact-flow-module") -IdProperty "Id" -CliIdParam "--contact-flow-module-id" -NameField "Name" -ListResponseField "ContactFlowModuleSummaryList"
    
    # 3. Quick Connects (must be deleted before routing profiles and queues)
    Write-Host "  Step 3: Deleting Quick Connects..." -ForegroundColor Cyan
    Remove-ConnectResources -ResourceType "Quick Connect" -ListArgs @("connect","list-quick-connects") -DeleteArgsTemplate @("connect","delete-quick-connect") -IdProperty "Id" -CliIdParam "--quick-connect-id" -NameField "Name" -ListResponseField "QuickConnectSummaryList"
    
    # Wait a moment for Quick Connects deletion to propagate
    Write-Host "  Waiting 5 seconds for Quick Connects deletion to propagate..." -ForegroundColor Gray
    Start-Sleep -Seconds 5
    
    # Verify Quick Connects are deleted
    Write-Host "  Verifying Quick Connects are deleted..." -ForegroundColor Gray
    $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $verifyQuickConnects = aws connect list-quick-connects --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $verifyQuickConnects = aws connect list-quick-connects --instance-id $instanceId --region $Region --output json 2>&1
    }
    $ErrorActionPreference = $oldErrorAction
    if ($LASTEXITCODE -eq 0 -and $verifyQuickConnects) {
      $quickConnectsObj = $verifyQuickConnects | ConvertFrom-Json
      if ($quickConnectsObj.QuickConnectSummaryList -and $quickConnectsObj.QuickConnectSummaryList.Count -gt 0) {
        Write-Host "  Warning: Still found $($quickConnectsObj.QuickConnectSummaryList.Count) Quick Connect(s). Retrying deletion..." -ForegroundColor Yellow
        Remove-ConnectResources -ResourceType "Quick Connect" -ListArgs @("connect","list-quick-connects") -DeleteArgsTemplate @("connect","delete-quick-connect") -IdProperty "Id" -CliIdParam "--quick-connect-id" -NameField "Name" -ListResponseField "QuickConnectSummaryList"
        Start-Sleep -Seconds 5
      }
    }
    
    # 4. Routing Profiles (must be deleted before queues)
    Write-Host "  Step 4: Deleting Routing Profiles..." -ForegroundColor Cyan
    Remove-ConnectResources -ResourceType "Routing Profile" -ListArgs @("connect","list-routing-profiles") -DeleteArgsTemplate @("connect","delete-routing-profile") -IdProperty "Id" -CliIdParam "--routing-profile-id" -NameField "Name" -ListResponseField "RoutingProfileSummaryList"
    
    # Wait a moment for Routing Profiles deletion to propagate
    Write-Host "  Waiting 5 seconds for Routing Profiles deletion to propagate..." -ForegroundColor Gray
    Start-Sleep -Seconds 5
    
    # Verify Routing Profiles are deleted
    Write-Host "  Verifying Routing Profiles are deleted..." -ForegroundColor Gray
    $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $verifyRoutingProfiles = aws connect list-routing-profiles --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $verifyRoutingProfiles = aws connect list-routing-profiles --instance-id $instanceId --region $Region --output json 2>&1
    }
    $ErrorActionPreference = $oldErrorAction
    if ($LASTEXITCODE -eq 0 -and $verifyRoutingProfiles) {
      $routingProfilesObj = $verifyRoutingProfiles | ConvertFrom-Json
      if ($routingProfilesObj.RoutingProfileSummaryList -and $routingProfilesObj.RoutingProfileSummaryList.Count -gt 0) {
        Write-Host "  Warning: Still found $($routingProfilesObj.RoutingProfileSummaryList.Count) Routing Profile(s). Retrying deletion..." -ForegroundColor Yellow
        Remove-ConnectResources -ResourceType "Routing Profile" -ListArgs @("connect","list-routing-profiles") -DeleteArgsTemplate @("connect","delete-routing-profile") -IdProperty "Id" -CliIdParam "--routing-profile-id" -NameField "Name" -ListResponseField "RoutingProfileSummaryList"
        Start-Sleep -Seconds 5
      }
    }
    
    # 4.5. Disassociate queues from any remaining routing profiles and fix default outbound queues
    Write-Host "  Step 4.5: Disassociating queues from remaining routing profiles (if any)..." -ForegroundColor Cyan
    try {
      # Helper to write compressed JSON to a temp file and return file:// path
      function New-TempJsonFile {
        param([Parameter(Mandatory=$true)][object]$Object)
        $tmp = [System.IO.Path]::GetTempFileName()
        $utf8NoBom = New-Object System.Text.UTF8Encoding $false
        [System.IO.File]::WriteAllText($tmp, ($Object | ConvertTo-Json -Compress -Depth 32), $utf8NoBom)
        return $tmp
      }

      # Get all queues (ids grouped by name)
      $ErrorActionPreference = "SilentlyContinue"
      if ($AwsProfile) {
        $allQueuesJson = aws connect list-queues --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
      } else {
        $allQueuesJson = aws connect list-queues --instance-id $instanceId --region $Region --output json 2>&1
      }
      $ErrorActionPreference = $oldErrorAction

      $allQueueIds = @()
      $allQueuesByName = @{}
      if ($LASTEXITCODE -eq 0 -and $allQueuesJson) {
        try {
          $aqObj = $allQueuesJson | ConvertFrom-Json
          foreach ($q in $aqObj.QueueSummaryList) {
            $qid = $q.Id
            if (-not $qid -and $q.QueueId) { $qid = $q.QueueId }
            if ($qid) { $allQueueIds += $qid }
            if ($qid -and $q.Name) { $allQueuesByName[$q.Name] = $qid }
          }
        } catch { }
      }

      # List remaining routing profiles (after deletion attempt)
      $ErrorActionPreference = "SilentlyContinue"
      if ($AwsProfile) {
        $rpLeftJson = aws connect list-routing-profiles --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
      } else {
        $rpLeftJson = aws connect list-routing-profiles --instance-id $instanceId --region $Region --output json 2>&1
      }
      $ErrorActionPreference = $oldErrorAction

      if ($LASTEXITCODE -eq 0 -and $rpLeftJson) {
        try {
          $rpLeft = $rpLeftJson | ConvertFrom-Json
          foreach ($rp in $rpLeft.RoutingProfileSummaryList) {
            $rpId = $rp.Id
            if (-not $rpId -and $rp.RoutingProfileId) { $rpId = $rp.RoutingProfileId }
            if (-not $rpId) { continue }

            # Get queues associated with this routing profile
            $ErrorActionPreference = "SilentlyContinue"
            if ($AwsProfile) {
              $rpQueuesJson = aws connect list-routing-profile-queues --instance-id $instanceId --routing-profile-id $rpId --region $Region --profile $AwsProfile --output json 2>&1
            } else {
              $rpQueuesJson = aws connect list-routing-profile-queues --instance-id $instanceId --routing-profile-id $rpId --region $Region --output json 2>&1
            }
            $ErrorActionPreference = $oldErrorAction

            $toDisassociate = @()
            if ($LASTEXITCODE -eq 0 -and $rpQueuesJson) {
              try {
                $rpQueues = $rpQueuesJson | ConvertFrom-Json
                foreach ($cfg in $rpQueues.RoutingProfileQueueConfigSummaryList) {
                  $cfgQueueId = $null
                  if ($cfg.QueueReference) {
                    $cfgQueueId = $cfg.QueueReference.Id
                    if (-not $cfgQueueId -and $cfg.QueueReference.QueueId) { $cfgQueueId = $cfg.QueueReference.QueueId }
                  }
                  if (-not $cfgQueueId -and $cfg.QueueId) { $cfgQueueId = $cfg.QueueId }
                  if ($cfgQueueId -and ($allQueueIds -contains $cfgQueueId)) {
                    # Prepare queue reference with channel for disassociation
                    $chan = $cfg.Channel
                    if (-not $chan) { $chan = "VOICE" }
                    $toDisassociate += @{ QueueId = $cfgQueueId; Channel = $chan }
                  }
                }
              } catch { }
            }

            if ($toDisassociate.Count -gt 0) {
              Write-Host "    Disassociating $($toDisassociate.Count) queue assignment(s) from routing profile: $rpId" -ForegroundColor Gray
              $tmpFile = New-TempJsonFile -Object $toDisassociate
              try {
                $ErrorActionPreference = "SilentlyContinue"
                $args = @("connect","disassociate-routing-profile-queues","--instance-id",$instanceId,"--routing-profile-id",$rpId,"--queue-references","file://$tmpFile","--region",$Region)
                if ($AwsProfile) { $args += @("--profile", $AwsProfile) }
                & aws $args 2>&1 | Out-Null
              } finally {
                if (Test-Path $tmpFile) { Remove-Item $tmpFile -Force -ErrorAction SilentlyContinue }
                $ErrorActionPreference = $oldErrorAction
              }
            }

            # Ensure default outbound queue doesn't point to a soon-to-be-deleted queue
            $ErrorActionPreference = "SilentlyContinue"
            if ($AwsProfile) {
              $rpDescJson = aws connect describe-routing-profile --instance-id $instanceId --routing-profile-id $rpId --region $Region --profile $AwsProfile --output json 2>&1
            } else {
              $rpDescJson = aws connect describe-routing-profile --instance-id $instanceId --routing-profile-id $rpId --region $Region --output json 2>&1
            }
            $ErrorActionPreference = $oldErrorAction

            if ($LASTEXITCODE -eq 0 -and $rpDescJson) {
              try {
                $rpDesc = $rpDescJson | ConvertFrom-Json
                $defQ = $rpDesc.RoutingProfile.DefaultOutboundQueueId
                if ($defQ -and ($allQueueIds -contains $defQ)) {
                  # Pick an alternate queue id (one not in deletion list)
                  $altQueueId = $null
                  if ($LASTEXITCODE -eq 0 -and $allQueuesJson) {
                    try {
                      $aqObj = $allQueuesJson | ConvertFrom-Json
                      foreach ($q in $aqObj.QueueSummaryList) {
                        $qid = $q.Id; if (-not $qid -and $q.QueueId) { $qid = $q.QueueId }
                        if ($qid -and ($allQueueIds -notcontains $qid)) { $altQueueId = $qid; break }
                      }
                    } catch { }
                  }
                  if (-not $altQueueId) {
                    # Choose a safe HoursOfOperation not in CFN-managed set; else create a temp hours
                    $safeHoursId = $null
                    $ErrorActionPreference = "SilentlyContinue"
                    if ($AwsProfile) { $hoursJson = aws connect list-hours-of-operations --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1 } else { $hoursJson = aws connect list-hours-of-operations --instance-id $instanceId --region $Region --output json 2>&1 }
                    $ErrorActionPreference = $oldErrorAction
                    if ($LASTEXITCODE -eq 0 -and $hoursJson) {
                      try { $hObj = $hoursJson | ConvertFrom-Json; foreach ($h in $hObj.HoursOfOperationSummaryList) { $hid = $h.Id; if ($hid -and ($targetHoursIds -notcontains $hid)) { $safeHoursId = $hid; break } } } catch { }
                    }
                    if (-not $safeHoursId) { $safeHoursId = Ensure-TempHoursId -InstanceId $instanceId -Region $Region }
                    if ($safeHoursId) { $altQueueId = Ensure-TempQueueId -InstanceId $instanceId -Region $Region -HoursId $safeHoursId }
                  }
                  if ($altQueueId) {
                    Write-Host "    Updating default outbound queue for routing profile $rpId" -ForegroundColor Gray
                    $ErrorActionPreference = "SilentlyContinue"
                    if ($AwsProfile) {
                      aws connect update-routing-profile-default-outbound-queue --instance-id $instanceId --routing-profile-id $rpId --default-outbound-queue-id $altQueueId --region $Region --profile $AwsProfile 2>&1 | Out-Null
                    } else {
                      aws connect update-routing-profile-default-outbound-queue --instance-id $instanceId --routing-profile-id $rpId --default-outbound-queue-id $altQueueId --region $Region 2>&1 | Out-Null
                    }
                    $ErrorActionPreference = $oldErrorAction
                  } else {
                    Write-Host "    No alternate/default queue available; queue deletion may still be blocked." -ForegroundColor Yellow
                  }
                }
              } catch { }
            }
          }
        } catch { }
      }
    } catch {
      Write-Host "    Warning: Failed Step 4.5 disassociation: $_" -ForegroundColor Yellow
    }
    
    # 5. Queues (can now be deleted since routing profiles and quick connects are gone)
    Write-Host "  Step 5: Deleting Queues..." -ForegroundColor Cyan
    Write-Host "  Note: Queues will only delete successfully if all routing profiles and quick connects are removed." -ForegroundColor Gray
    
    # Delete queues with retry logic
    $maxQueueRetries = 3
    $queueRetryCount = 0
    $queuesDeleted = $false
    
    while (-not $queuesDeleted -and $queueRetryCount -lt $maxQueueRetries) {
      $queueRetryCount++
      Write-Host "  Queue deletion attempt $queueRetryCount of $maxQueueRetries..." -ForegroundColor Gray
      
      # Fetch current queues and delete only CFN-managed ones (targetQueueIds)
      $ErrorActionPreference = "SilentlyContinue"
      if ($AwsProfile) { $currQueuesJson = aws connect list-queues --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1 } else { $currQueuesJson = aws connect list-queues --instance-id $instanceId --region $Region --output json 2>&1 }
      $ErrorActionPreference = $oldErrorAction
      $currManaged = @()
      if ($LASTEXITCODE -eq 0 -and $currQueuesJson) {
        try {
          $cObj = $currQueuesJson | ConvertFrom-Json
          foreach ($q in $cObj.QueueSummaryList) {
            $qid = $q.Id; if (-not $qid -and $q.QueueId) { $qid = $q.QueueId }
            if ($qid -and (($targetQueueIds.Count -gt 0 -and ($targetQueueIds -contains $qid)) -or $targetQueueIds.Count -eq 0)) { $currManaged += $qid }
          }
        } catch { }
      }
      foreach ($qid in $currManaged) {
        Write-Host "    Deleting queue: $qid" -ForegroundColor Gray
        $ErrorActionPreference = "SilentlyContinue"
        if ($AwsProfile) { aws connect delete-queue --instance-id $instanceId --queue-id $qid --region $Region --profile $AwsProfile 2>&1 | Out-Null } else { aws connect delete-queue --instance-id $instanceId --queue-id $qid --region $Region 2>&1 | Out-Null }
        $ErrorActionPreference = $oldErrorAction
      }
      
      # Wait for deletion to propagate
      Start-Sleep -Seconds 5
      
      # Verify queues are deleted
      $ErrorActionPreference = "SilentlyContinue"
      if ($AwsProfile) { $verifyQueues = aws connect list-queues --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1 } else { $verifyQueues = aws connect list-queues --instance-id $instanceId --region $Region --output json 2>&1 }
      $ErrorActionPreference = $oldErrorAction
      
      if ($LASTEXITCODE -eq 0 -and $verifyQueues) {
        $queuesObj = $verifyQueues | ConvertFrom-Json
        # Consider deletion successful if none of the CFN-managed queues remain
        $remainingManaged = @()
        foreach ($q in $queuesObj.QueueSummaryList) {
          $qid = $q.Id; if (-not $qid -and $q.QueueId) { $qid = $q.QueueId }
          if ($qid -and ($targetQueueIds -contains $qid)) { $remainingManaged += $qid }
        }
        if ($remainingManaged.Count -eq 0) {
          $queuesDeleted = $true
          Write-Host "  [OK] All queues successfully deleted" -ForegroundColor Green
        } else {
          Write-Host "  Warning: Still found $($remainingManaged.Count) CFN-managed queue(s) remaining" -ForegroundColor Yellow
          if ($queueRetryCount -lt $maxQueueRetries) {
            Write-Host "  Waiting 10 seconds before retry..." -ForegroundColor Gray
            Start-Sleep -Seconds 10
            # Re-check routing profiles and quick connects before retrying
            Write-Host "  Re-checking routing profiles and quick connects..." -ForegroundColor Gray
            $ErrorActionPreference = "SilentlyContinue"
            if ($AwsProfile) {
              $checkRP = aws connect list-routing-profiles --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
              $checkQC = aws connect list-quick-connects --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
            } else {
              $checkRP = aws connect list-routing-profiles --instance-id $instanceId --region $Region --output json 2>&1
              $checkQC = aws connect list-quick-connects --instance-id $instanceId --region $Region --output json 2>&1
            }
            $ErrorActionPreference = $oldErrorAction
            if ($LASTEXITCODE -eq 0 -and $checkRP) {
              $rpObj = $checkRP | ConvertFrom-Json
              if ($rpObj.RoutingProfileSummaryList -and $rpObj.RoutingProfileSummaryList.Count -gt 0) {
                Write-Host "  Found remaining routing profiles. Deleting again..." -ForegroundColor Yellow
                Remove-ConnectResources -ResourceType "Routing Profile" -ListArgs @("connect","list-routing-profiles") -DeleteArgsTemplate @("connect","delete-routing-profile") -IdProperty "Id" -CliIdParam "--routing-profile-id" -NameField "Name" -ListResponseField "RoutingProfileSummaryList"
                Start-Sleep -Seconds 5
              }
            }
            if ($LASTEXITCODE -eq 0 -and $checkQC) {
              $qcObj = $checkQC | ConvertFrom-Json
              if ($qcObj.QuickConnectSummaryList -and $qcObj.QuickConnectSummaryList.Count -gt 0) {
                Write-Host "  Found remaining quick connects. Deleting again..." -ForegroundColor Yellow
                Remove-ConnectResources -ResourceType "Quick Connect" -ListArgs @("connect","list-quick-connects") -DeleteArgsTemplate @("connect","delete-quick-connect") -IdProperty "Id" -CliIdParam "--quick-connect-id" -NameField "Name" -ListResponseField "QuickConnectSummaryList"
                Start-Sleep -Seconds 5
              }
            }
          }
        }
      } else {
        # If we can't list queues, assume they're deleted
        $queuesDeleted = $true
        Write-Host "  [OK] Unable to list queues (may be deleted or instance not accessible)" -ForegroundColor Green
      }
    }
    
    if (-not $queuesDeleted) {
      Write-Host "  [WARNING] Some queues may still exist after $maxQueueRetries attempts" -ForegroundColor Yellow
      Write-Host "  This may cause CloudFormation stack deletion to fail." -ForegroundColor Yellow
      Write-Host "  You may need to manually delete remaining queues via AWS Console." -ForegroundColor Yellow
    }
    
    # 6. Hours of Operation
    Write-Host "  Step 6: Deleting Hours of Operation..." -ForegroundColor Cyan
    Remove-ConnectResources -ResourceType "Hours of Operation" -ListArgs @("connect","list-hours-of-operations") -DeleteArgsTemplate @("connect","delete-hours-of-operation") -IdProperty "Id" -CliIdParam "--hours-of-operation-id" -NameField "Name" -ListResponseField "HoursOfOperationSummaryList"
    
    # 7. Prompts
    Write-Host "  Step 7: Deleting Prompts..." -ForegroundColor Cyan
    Remove-ConnectResources -ResourceType "Prompt" -ListArgs @("connect","list-prompts") -DeleteArgsTemplate @("connect","delete-prompt") -IdProperty "Id" -CliIdParam "--prompt-id" -NameField "Name" -ListResponseField "PromptSummaryList"
    
    # 8. Wisdom Assistants (Amazon Q in Connect)
    Write-Host "  Step 8: Deleting Wisdom Assistants..." -ForegroundColor Cyan
    $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $assistantsJson = aws connect list-assistants --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $assistantsJson = aws connect list-assistants --instance-id $instanceId --region $Region --output json 2>&1
    }
    $ErrorActionPreference = $oldErrorAction
    
    if ($LASTEXITCODE -eq 0 -and $assistantsJson) {
      try {
        $assistantsObj = $assistantsJson | ConvertFrom-Json
        if ($assistantsObj.AssistantSummaryList) {
          foreach ($assistant in $assistantsObj.AssistantSummaryList) {
            $assistantId = $assistant.AssistantId
            $assistantName = if ($assistant.Name) { $assistant.Name } else { $assistantId }
            Write-Host "      Deleting Wisdom Assistant: $assistantName ($assistantId)..." -ForegroundColor Gray
            
            $ErrorActionPreference = "SilentlyContinue"
            if ($AwsProfile) {
              $deleteResult = aws connect delete-assistant --instance-id $instanceId --assistant-id $assistantId --region $Region --profile $AwsProfile 2>&1
            } else {
              $deleteResult = aws connect delete-assistant --instance-id $instanceId --assistant-id $assistantId --region $Region 2>&1
            }
            $ErrorActionPreference = $oldErrorAction
            
            if ($LASTEXITCODE -ne 0 -and $deleteResult -notmatch "NotFound|does not exist") {
              Write-Host "        Warning: Failed to delete Wisdom Assistant $assistantName : $deleteResult" -ForegroundColor DarkYellow
            }
          }
        }
      } catch {
        Write-Host "    Warning: Error processing Wisdom Assistants : $_" -ForegroundColor DarkYellow
      }
    }
    
    Write-Host "  Connect resource pre-cleanup completed. Stacks can now be safely deleted." -ForegroundColor Green
  } else {
    Write-Host "  No Connect instance found with alias: $instanceAlias. Skipping Connect resource pre-cleanup." -ForegroundColor Gray
  }
} catch {
  Write-Host "  Warning: Error during Connect resource pre-cleanup: $_" -ForegroundColor Yellow
  Write-Host "  Continuing with stack deletion (may fail if queues are still assigned to routing profiles)..." -ForegroundColor Yellow
}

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

$pendingStacksForIam = Get-CloudFormationStacksByPrefix -Prefix $stackPrefix
if ($pendingStacksForIam.Count -gt 0) {
  Write-Host "Skipping IAM/SLR cleanup because $($pendingStacksForIam.Count) stack(s) are still present." -ForegroundColor Yellow
  Write-Host "  Remaining stacks: $([string]::Join(', ', $pendingStacksForIam))" -ForegroundColor Yellow
} else {
  # 10) IAM cleanup: remove roles, managed policies, and service-linked roles (post-stack)
  if ($RemoveServiceLinkedRoles) {
    Write-Host 'Preparing to delete service-linked roles. Before continuing:' -ForegroundColor Yellow
    Write-Host '  1. Check CloudFormation Events for the most recent DELETE_FAILED entry to confirm which role is blocking deletion.' -ForegroundColor Gray
    Write-Host '  2. Ensure the Amazon Connect instance has no queues, routing profiles, quick connects, prompts, hours, or Wisdom assistants (rerun aws connect delete-* until list-queues/list-routing-profiles return zero).' -ForegroundColor Gray
    Write-Host '  3. Verify every Lex V2 bot/export/import is gone (aws lex-models-v2 list-bots/list-exports/list-imports).' -ForegroundColor Gray
    Write-Host '  4. Allow 5–10 minutes after removing the last dependency so IAM can propagate before deleting the SLR.' -ForegroundColor Gray
    Write-Host '  5. If deletion still hangs, cancel the stack rollback, delete the SLR manually (aws iam delete-service-linked-role --role-name <name>), then retry delete-stack.' -ForegroundColor Gray
  }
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
    if ($RemoveServiceLinkedRoles) {
      if ($discoveredSlrNames) { $slrNamesToDelete += $discoveredSlrNames }
      $connectSlrCandidates = @()
      $expectedConnectSlr = Get-ConnectServiceLinkedRoleName -Project $Project -Environment $Environment -AccountId $Account
      if ($expectedConnectSlr) { $connectSlrCandidates += $expectedConnectSlr }
      $legacyConnectSlrSuffixes = @("project-dev")
      foreach ($legacySuffix in $legacyConnectSlrSuffixes) {
        $legacySlrName = Get-ConnectServiceLinkedRoleName -Project $Project -Environment $Environment -AccountId $Account -Suffix $legacySuffix
        if ($legacySlrName) { $connectSlrCandidates += $legacySlrName }
      }
      if ($connectSlrCandidates.Count -gt 0) { $slrNamesToDelete += $connectSlrCandidates }
    }

    if ($AwsProfile) { $rolesJson = aws iam list-roles --output json --profile $AwsProfile 2>&1 } else { $rolesJson = aws iam list-roles --output json 2>&1 }
    if ($LASTEXITCODE -eq 0 -and $rolesJson) {
      $rolesObj = Safe-FromJson -Json $rolesJson
      if ($rolesObj -and $rolesObj.Roles) {
        foreach ($r in $rolesObj.Roles) {
          if (Test-ResourceMatch -Value $r.RoleName -Prefixes $resourcePrefixes -StartsWith) { $roleNamesToDelete += $r.RoleName }
        }
      }
    }

    if ($AwsProfile) { $polJson = aws iam list-policies --scope Local --only-attached false --output json --profile $AwsProfile 2>&1 } else { $polJson = aws iam list-policies --scope Local --only-attached false --output json 2>&1 }
    if ($LASTEXITCODE -eq 0 -and $polJson) {
      $polObj = Safe-FromJson -Json $polJson
      if ($polObj -and $polObj.Policies) {
        foreach ($p in $polObj.Policies) {
          if (Test-ResourceMatch -Value $p.PolicyName -Prefixes $resourcePrefixes -StartsWith) { $policyNamesToDelete += $p.PolicyName }
        }
      }
    }

    $roleNamesToDelete = $roleNamesToDelete | Where-Object { $_ } | Select-Object -Unique
    $policyNamesToDelete = $policyNamesToDelete | Where-Object { $_ } | Select-Object -Unique
    if ($RemoveServiceLinkedRoles) {
      $slrNamesToDelete = $slrNamesToDelete | Where-Object { $_ } | Select-Object -Unique
    } else {
      $slrNamesToDelete = @()
    }

    Write-Host "  Roles to consider: $($roleNamesToDelete.Count)" -ForegroundColor Gray
    Write-Host "  Managed/Inline Policies to consider (by name): $($policyNamesToDelete.Count)" -ForegroundColor Gray
    if ($RemoveServiceLinkedRoles) {
      Write-Host "  Service-Linked Roles to consider: $($slrNamesToDelete.Count)" -ForegroundColor Gray
      if ($slrNamesToDelete.Count -gt 0) {
        Write-Host "    SLR candidates: $([string]::Join(', ', $slrNamesToDelete))" -ForegroundColor DarkGray
      }
    } else {
      Write-Host "  Service-Linked Roles: skipped (RemoveServiceLinkedRoles disabled)" -ForegroundColor Gray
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

    if ($RemoveServiceLinkedRoles -and $slrNamesToDelete.Count -gt 0) {
      try {
        foreach ($slr in $slrNamesToDelete) {
          $name = Normalize-RoleName -Name $slr
          if ($AwsProfile) { $probe = aws iam get-role --role-name $name --output json --profile $AwsProfile 2>&1 } else { $probe = aws iam get-role --role-name $name --output json 2>&1 }
          if ($LASTEXITCODE -eq 0 -and $probe) {
            Write-Host "  Deleting service-linked role: $name" -ForegroundColor Yellow
            Remove-ServiceLinkedRole -RoleName $name
          }
        }
      }
      catch { Write-Host "  Warning deleting service-linked roles: $_" -ForegroundColor Yellow }
    } elseif (-not $RemoveServiceLinkedRoles) {
      Write-Host "  Service-linked role deletion skipped." -ForegroundColor Gray
    }
  } catch {
    Write-Host "  Warning during IAM cleanup (continuing): $_" -ForegroundColor Yellow
  } finally {
    if ($oldEA_GlobalIam) { $ErrorActionPreference = $oldEA_GlobalIam }
  }
}

if ($RemoveServiceLinkedRoles) {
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
} else {
  Write-Host "Skipping Lex V2 service-linked role deletion (RemoveServiceLinkedRoles disabled)." -ForegroundColor Gray
}
# 5) Optionally remove bootstrap (disabled to preserve CDKToolkit resources)
Write-Host "Skipping CDK bootstrap (CDKToolkit) removal to keep deployment roles/buckets intact." -ForegroundColor Cyan

Write-Host ""
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Post-destruction resource checks" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# 5.5) Final cleanup of any remaining Amazon Connect resources before instance deletion
# Note: Most resources should have been deleted in step 3.6, but we check again here
# in case some were created after the pre-cleanup or weren't caught the first time.
Write-Host "Final cleanup of any remaining Amazon Connect resources (before instance deletion)" -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  # Find the Connect instance ID
  $instanceId = $null
  if ($AwsProfile) {
    $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
  } else {
    $instancesJson = aws connect list-instances --region $Region --output json 2>&1
  }
  
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $instancesJson) {
    $instancesObj = $instancesJson | ConvertFrom-Json
    foreach ($instance in $instancesObj.InstanceSummaryList) {
      if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
        $instanceId = $instance.Id
        break
      }
    }
  }
  
  if ($instanceId) {
    Write-Host "  Found Connect instance: $instanceId. Checking for any remaining resources..." -ForegroundColor Yellow
    
    # Quick check for remaining queues (most common blocker)
    $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $queuesJson = aws connect list-queues --instance-id $instanceId --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $queuesJson = aws connect list-queues --instance-id $instanceId --region $Region --output json 2>&1
    }
    $ErrorActionPreference = $oldErrorAction
    
    if ($LASTEXITCODE -eq 0 -and $queuesJson) {
      $queuesObj = $queuesJson | ConvertFrom-Json
      if ($queuesObj.QueueSummaryList -and $queuesObj.QueueSummaryList.Count -gt 0) {
        Write-Host "  Warning: Found $($queuesObj.QueueSummaryList.Count) remaining queue(s). These should have been deleted in pre-cleanup." -ForegroundColor Yellow
        Write-Host "  Attempting to delete remaining queues..." -ForegroundColor Yellow
        foreach ($queue in $queuesObj.QueueSummaryList) {
          $queueId = $queue.QueueId
          if ($queueId -match "^arn:") {
            $parts = $queueId -split '/'
            $queueId = $parts[-1]
          }
          $ErrorActionPreference = "SilentlyContinue"
          if ($AwsProfile) {
            aws connect delete-queue --instance-id $instanceId --queue-id $queueId --region $Region --profile $AwsProfile 2>&1 | Out-Null
          } else {
            aws connect delete-queue --instance-id $instanceId --queue-id $queueId --region $Region 2>&1 | Out-Null
          }
          $ErrorActionPreference = $oldErrorAction
        }
      }
    }
    
    Write-Host "  Final Connect resource check completed." -ForegroundColor Green
  } else {
    Write-Host "  No Connect instance found. Skipping final cleanup." -ForegroundColor Gray
  }
} catch {
  Write-Host "  Warning: Error during final Connect resource cleanup: $_" -ForegroundColor Yellow
}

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
      if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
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
        # 4. Matches /aws/lambda/{project}-{environment}-* (Lambda function log groups)
        # 5. Matches /aws/lambda/{project}-{environment}-*/* (nested Lambda log groups)
        if (
          (Test-ResourceMatch -Value $logGroupName -Prefixes $resourcePrefixes) -or
          ($logGroupName -like "/aws/connect/$projectEnvSlash/*") -or
          ($logGroupName -like "/aws/connect/$projectEnvDash/*") -or
          ($logGroupName -like "/aws/lambda/$projectEnvDash-*") -or
          ($logGroupName -like "/aws/lambda/$projectEnvDash-*/*")
        ) {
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
      
      # First, try to delete log streams if they exist (some log groups may have retention policies preventing deletion)
      Write-Host "    Checking for log streams in $($logGroup.logGroupName)..." -ForegroundColor Gray
      $oldErrorAction = $ErrorActionPreference
      $ErrorActionPreference = "SilentlyContinue"
      $streamsCmd = @("logs","describe-log-streams","--log-group-name",$logGroup.logGroupName,"--region",$Region,"--max-items","1","--output","json")
      if ($AwsProfile) { $streamsCmd += @("--profile", $AwsProfile) }
      $streamsCheck = & aws $streamsCmd 2>&1
      $ErrorActionPreference = $oldErrorAction
      
      # Delete the log group with retry logic
      Write-Host "    Deleting log group $($logGroup.logGroupName)..." -ForegroundColor Yellow
      $deleteSuccess = $false
      $maxRetries = 5
      $retryCount = 0
      
      while (-not $deleteSuccess -and $retryCount -lt $maxRetries) {
        $oldErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        
        $deleteCmd = @("logs","delete-log-group","--log-group-name",$logGroup.logGroupName,"--region",$Region)
        if ($AwsProfile) { $deleteCmd += @("--profile", $AwsProfile) }
        $deleteLogResult = & aws $deleteCmd 2>&1
        
        $ErrorActionPreference = $oldErrorAction
        
        if ($LASTEXITCODE -eq 0) {
          Write-Host "    [OK] Log group $($logGroup.logGroupName) deleted successfully" -ForegroundColor Green
          $deleteSuccess = $true
        } else {
          # Check if error is because log group doesn't exist (already deleted)
          if ($deleteLogResult -match "ResourceNotFoundException|does not exist") {
            Write-Host "    [OK] Log group $($logGroup.logGroupName) already deleted" -ForegroundColor Green
          $deleteSuccess = $true
        } else {
          $retryCount++
          if ($retryCount -lt $maxRetries) {
              Write-Host "    [RETRY $retryCount/$maxRetries] Retrying deletion in 3 seconds..." -ForegroundColor Yellow
              Start-Sleep -Seconds 3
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
        if (Test-ResourceMatch -Value $bot.botName -Prefixes $resourcePrefixes -StartsWith) {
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

if ($RemoveServiceLinkedRoles) {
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
} else {
  Write-Host "Skipping Lex V2 service-linked role retry (RemoveServiceLinkedRoles disabled)." -ForegroundColor Gray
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
        if (Test-ResourceMatch -Value $tableName -Prefixes $resourcePrefixes -StartsWith) {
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

# 9) Comprehensive S3 bucket cleanup - Find, Empty, and Delete ALL buckets
Write-Host "Comprehensive S3 bucket cleanup (find, empty, and delete all matching buckets)" -ForegroundColor Cyan
try {
  # Helper function to delete objects in batches
  function Invoke-DeleteBatch {
    param([string]$BucketName,[array]$Batch,[string]$RegionForBucket)
    $deleteRequest = @{ Objects = $Batch }
    $json = $deleteRequest | ConvertTo-Json -Compress -Depth 10
    $tmp = [System.IO.Path]::GetTempFileName()
    try {
      $utf8NoBom = New-Object System.Text.UTF8Encoding $false
      [System.IO.File]::WriteAllText($tmp, $json, $utf8NoBom)
      $fileUri = "file://$tmp"
      $awsCmd = @("s3api","delete-objects","--bucket",$BucketName,"--delete",$fileUri,"--region",$RegionForBucket,"--output","json")
      if ($AwsProfile) { $awsCmd += @("--profile", $AwsProfile) }
      $result = & aws $awsCmd 2>&1
      return $result
    } finally { if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue } }
  }

  # Comprehensive function to empty and delete a bucket
  function Remove-S3BucketCompletely {
    param([string]$BucketName)
    Write-Host "  Processing bucket: $BucketName" -ForegroundColor Yellow
    Write-Host "  --------------------" -ForegroundColor Yellow
    
    # Resolve bucket region (do not fail early; proceed with best-effort region)
    $bucketRegion = $Region
    try {
      $oldEA = $ErrorActionPreference
      $ErrorActionPreference = "SilentlyContinue"
      $locCmd = @("s3api","get-bucket-location","--bucket",$BucketName)
      if ($AwsProfile) { $locCmd += @("--profile",$AwsProfile) }
      $locJson = & aws $locCmd 2>&1
      $ErrorActionPreference = $oldEA
      if ($LASTEXITCODE -eq 0 -and $locJson) {
        $locObj = $locJson | ConvertFrom-Json
        $lc = $locObj.LocationConstraint
        if ([string]::IsNullOrWhiteSpace($lc)) { $lc = "us-east-1" }
        $bucketRegion = $lc
        Write-Host "    Detected bucket region: $bucketRegion" -ForegroundColor Gray
      }
    } catch { }

    # Best-effort: disable versioning and remove configs that can interfere with deletion
    try {
      $ErrorActionPreference = "SilentlyContinue"
      $cfgCmds = @(
        @("s3api","put-bucket-versioning","--bucket",$BucketName,"--versioning-configuration","Status=Suspended","--region",$bucketRegion),
        @("s3api","delete-bucket-replication","--bucket",$BucketName,"--region",$bucketRegion),
        @("s3api","delete-bucket-policy","--bucket",$BucketName,"--region",$bucketRegion),
        @("s3api","delete-bucket-lifecycle","--bucket",$BucketName,"--region",$bucketRegion),
        @("s3api","delete-public-access-block","--bucket",$BucketName,"--region",$bucketRegion),
        @("s3api","delete-bucket-encryption","--bucket",$BucketName,"--region",$bucketRegion),
        @("s3api","delete-bucket-ownership-controls","--bucket",$BucketName,"--region",$bucketRegion),
        @("s3api","delete-bucket-website","--bucket",$BucketName,"--region",$bucketRegion)
      )
      foreach ($c in $cfgCmds) {
        $cmd = $c
        if ($AwsProfile) { $cmd += @("--profile",$AwsProfile) }
        & aws $cmd 2>&1 | Out-Null
      }
      $ErrorActionPreference = $oldEA
    } catch { $ErrorActionPreference = $oldEA }

    # Abort multipart uploads which block bucket deletions
    try {
      $oldEA = $ErrorActionPreference
      $ErrorActionPreference = "SilentlyContinue"
      $listMpu = @("s3api","list-multipart-uploads","--bucket",$BucketName,"--region",$bucketRegion,"--output","json")
      if ($AwsProfile) { $listMpu += @("--profile",$AwsProfile) }
      $mpuResp = & aws $listMpu 2>&1
      $ErrorActionPreference = $oldEA
      if ($LASTEXITCODE -eq 0 -and $mpuResp) {
        $mpuObj = $mpuResp | ConvertFrom-Json
        if ($mpuObj.Uploads) {
          foreach ($up in $mpuObj.Uploads) {
            $k = $up.Key; $uid = $up.UploadId
            $ErrorActionPreference = "SilentlyContinue"
            $abort = @("s3api","abort-multipart-upload","--bucket",$BucketName,"--key",$k,"--upload-id",$uid,"--region",$bucketRegion)
            if ($AwsProfile) { $abort += @("--profile",$AwsProfile) }
            & aws $abort 2>&1 | Out-Null
            $ErrorActionPreference = $oldEA
          }
        }
      }
    } catch { }

    # Step 1: Delete all object versions and delete markers (with retry loop until truly empty)
    Write-Host "    Step 1: Deleting all object versions and delete markers..." -ForegroundColor Cyan
    $maxRetries = 5
    $retryCount = 0
    $totalVersionCount = 0
    $totalMarkerCount = 0
    
    while ($retryCount -lt $maxRetries) {
      $versionCount = 0
      $markerCount = 0
      $hasMoreVersions = $true
      $keyMarker = $null
      $versionIdMarker = $null
      
      while ($hasMoreVersions) {
        $listCmd = @("s3api","list-object-versions","--bucket",$BucketName,"--region",$bucketRegion,"--output","json")
        if ($AwsProfile) { $listCmd += @("--profile", $AwsProfile) }
        if ($keyMarker) { $listCmd += @("--key-marker", $keyMarker) }
        if ($versionIdMarker) { $listCmd += @("--version-id-marker", $versionIdMarker) }
        
        $ErrorActionPreference = "SilentlyContinue"
        $versionsResp = & aws $listCmd 2>&1
        $ErrorActionPreference = $oldEA
        
        if ($LASTEXITCODE -ne 0) { break }
        
        try {
          $versionsObj = $versionsResp | ConvertFrom-Json
          
          # Process delete markers
          if ($versionsObj.DeleteMarkers -and $versionsObj.DeleteMarkers.Count -gt 0) {
            $markerCount += $versionsObj.DeleteMarkers.Count
            $deleteMarkers = @()
            foreach ($marker in $versionsObj.DeleteMarkers) {
              $deleteMarkers += @{Key = $marker.Key; VersionId = $marker.VersionId}
            }
            # Delete in batches of 1000
            for ($i = 0; $i -lt $deleteMarkers.Count; $i += 1000) {
              $batch = $deleteMarkers[$i..([Math]::Min($i + 999, $deleteMarkers.Count - 1))]
              Invoke-DeleteBatch -BucketName $BucketName -Batch $batch -RegionForBucket $bucketRegion | Out-Null
            }
          }
          
          # Process object versions
          if ($versionsObj.Versions -and $versionsObj.Versions.Count -gt 0) {
            $versionCount += $versionsObj.Versions.Count
            $deleteVersions = @()
            foreach ($version in $versionsObj.Versions) {
              $deleteVersions += @{Key = $version.Key; VersionId = $version.VersionId}
            }
            # Delete in batches of 1000
            for ($i = 0; $i -lt $deleteVersions.Count; $i += 1000) {
              $batch = $deleteVersions[$i..([Math]::Min($i + 999, $deleteVersions.Count - 1))]
              Invoke-DeleteBatch -BucketName $BucketName -Batch $batch -RegionForBucket $bucketRegion | Out-Null
            }
          }
          
          $hasMoreVersions = $versionsObj.IsTruncated
          if ($hasMoreVersions) {
            $keyMarker = $versionsObj.NextKeyMarker
            $versionIdMarker = $versionsObj.NextVersionIdMarker
          } else {
            # No more pages, but check if we actually deleted anything
            if ($versionCount -eq 0 -and $markerCount -eq 0) {
              break
            }
          }
        } catch {
          Write-Host "      Warning: Error processing versions: $_" -ForegroundColor Yellow
          break
        }
      }
      
      $totalVersionCount += $versionCount
      $totalMarkerCount += $markerCount
      
      if ($versionCount -gt 0 -or $markerCount -gt 0) {
        Write-Host "      Deleted $versionCount version(s) and $markerCount delete marker(s) (attempt $($retryCount + 1))" -ForegroundColor Green
        Start-Sleep -Seconds 2
        $retryCount++
      } else {
        # No versions/markers found, verify bucket is truly empty
        $ErrorActionPreference = "SilentlyContinue"
        $verifyCmd = @("s3api","list-object-versions","--bucket",$BucketName,"--region",$bucketRegion,"--max-items","1","--output","json")
        if ($AwsProfile) { $verifyCmd += @("--profile", $AwsProfile) }
        $verifyResp = & aws $verifyCmd 2>&1
        $ErrorActionPreference = $oldEA
        if ($LASTEXITCODE -eq 0 -and $verifyResp) {
          try {
            $verifyObj = $verifyResp | ConvertFrom-Json
            if ((!$verifyObj.Versions -or $verifyObj.Versions.Count -eq 0) -and 
                (!$verifyObj.DeleteMarkers -or $verifyObj.DeleteMarkers.Count -eq 0)) {
              break
            }
          } catch { }
        } else {
          # Can't verify, assume empty
          break
        }
        $retryCount++
      }
    }
    
    if ($totalVersionCount -gt 0 -or $totalMarkerCount -gt 0) {
      Write-Host "      Total deleted: $totalVersionCount version(s) and $totalMarkerCount delete marker(s)" -ForegroundColor Green
    }

    # Step 2: Delete all current objects (for non-versioned buckets)
    Write-Host "    Step 2: Deleting all current objects..." -ForegroundColor Cyan
    $objectCount = 0
    $hasMoreObjects = $true
    $continuationToken = $null
    
    while ($hasMoreObjects) {
      $listCmd = @("s3api","list-objects-v2","--bucket",$BucketName,"--region",$bucketRegion,"--output","json")
      if ($AwsProfile) { $listCmd += @("--profile", $AwsProfile) }
      if ($continuationToken) { $listCmd += @("--continuation-token", $continuationToken) }
      
      $ErrorActionPreference = "SilentlyContinue"
      $objectsResp = & aws $listCmd 2>&1
      $ErrorActionPreference = $oldEA
      
      if ($LASTEXITCODE -ne 0) { break }
      
      try {
        $objectsObj = $objectsResp | ConvertFrom-Json
        if ($objectsObj.Contents -and $objectsObj.Contents.Count -gt 0) {
          $objectCount += $objectsObj.Contents.Count
          $deleteObjects = @()
          foreach ($obj in $objectsObj.Contents) {
            $deleteObjects += @{Key = $obj.Key}
          }
          # Delete in batches of 1000
          for ($i = 0; $i -lt $deleteObjects.Count; $i += 1000) {
            $batch = $deleteObjects[$i..([Math]::Min($i + 999, $deleteObjects.Count - 1))]
            Invoke-DeleteBatch -BucketName $BucketName -Batch $batch -RegionForBucket $bucketRegion | Out-Null
          }
        }
        $hasMoreObjects = $objectsObj.IsTruncated
        if ($hasMoreObjects) {
          $continuationToken = $objectsObj.NextContinuationToken
        }
      } catch {
        Write-Host "      Warning: Error processing objects: $_" -ForegroundColor Yellow
        break
      }
    }
    
    if ($objectCount -gt 0) {
      Write-Host "      Deleted $objectCount current object(s)" -ForegroundColor Green
    }

    # Step 3: Use s3 rm as final cleanup
    Write-Host "    Step 3: Final cleanup with s3 rm..." -ForegroundColor Cyan
    $ErrorActionPreference = "SilentlyContinue"
    $rmCmd = @("s3","rm","s3://$BucketName","--recursive","--region",$bucketRegion)
    if ($AwsProfile) { $rmCmd += @("--profile", $AwsProfile) }
    & aws $rmCmd 2>&1 | Out-Null
    $ErrorActionPreference = $oldEA

    # Give AWS time to propagate deletions
    Start-Sleep -Seconds 3

    # Step 4: Verify bucket is empty and delete it
    Write-Host "    Step 4: Verifying bucket is empty and deleting..." -ForegroundColor Cyan
    $ErrorActionPreference = "SilentlyContinue"
    $verifyCmd = @("s3api","list-objects-v2","--bucket",$BucketName,"--region",$bucketRegion,"--max-items","1","--output","json")
    if ($AwsProfile) { $verifyCmd += @("--profile", $AwsProfile) }
    $verifyResp = & aws $verifyCmd 2>&1
    $ErrorActionPreference = $oldEA
    
    if ($LASTEXITCODE -eq 0 -and $verifyResp) {
      try {
        $verifyObj = $verifyResp | ConvertFrom-Json
        if ($verifyObj.Contents -and $verifyObj.Contents.Count -gt 0) {
          Write-Host "      Warning: Bucket still contains objects. Retrying deletion..." -ForegroundColor Yellow
          Start-Sleep -Seconds 5
        }
      } catch { }
    }

    # Final verification: check for any remaining versions/objects before deletion
    Write-Host "    Final check: Verifying bucket is truly empty..." -ForegroundColor Cyan
    $finalCheckPassed = $true
    $ErrorActionPreference = "SilentlyContinue"
    
    # Check for remaining versions
    $finalVersionsCmd = @("s3api","list-object-versions","--bucket",$BucketName,"--region",$bucketRegion,"--max-items","1","--output","json")
    if ($AwsProfile) { $finalVersionsCmd += @("--profile", $AwsProfile) }
    $finalVersionsResp = & aws $finalVersionsCmd 2>&1
    if ($LASTEXITCODE -eq 0 -and $finalVersionsResp) {
      try {
        $finalVersionsObj = $finalVersionsResp | ConvertFrom-Json
        if (($finalVersionsObj.Versions -and $finalVersionsObj.Versions.Count -gt 0) -or 
            ($finalVersionsObj.DeleteMarkers -and $finalVersionsObj.DeleteMarkers.Count -gt 0)) {
          Write-Host "      Warning: Bucket still has versions/markers. Retrying version deletion..." -ForegroundColor Yellow
          # Retry version deletion one more time
          $retryVersionsCmd = @("s3api","list-object-versions","--bucket",$BucketName,"--region",$bucketRegion,"--output","json")
          if ($AwsProfile) { $retryVersionsCmd += @("--profile", $AwsProfile) }
          $retryVersionsResp = & aws $retryVersionsCmd 2>&1
          if ($LASTEXITCODE -eq 0 -and $retryVersionsResp) {
            $retryVersionsObj = $retryVersionsResp | ConvertFrom-Json
            $retryDeleteMarkers = @()
            if ($retryVersionsObj.DeleteMarkers) {
              foreach ($marker in $retryVersionsObj.DeleteMarkers) {
                $retryDeleteMarkers += @{Key = $marker.Key; VersionId = $marker.VersionId}
              }
            }
            $retryDeleteVersions = @()
            if ($retryVersionsObj.Versions) {
              foreach ($version in $retryVersionsObj.Versions) {
                $retryDeleteVersions += @{Key = $version.Key; VersionId = $version.VersionId}
              }
            }
            if ($retryDeleteMarkers.Count -gt 0) {
              Invoke-DeleteBatch -BucketName $BucketName -Batch $retryDeleteMarkers -RegionForBucket $bucketRegion | Out-Null
            }
            if ($retryDeleteVersions.Count -gt 0) {
              Invoke-DeleteBatch -BucketName $BucketName -Batch $retryDeleteVersions -RegionForBucket $bucketRegion | Out-Null
            }
          }
          Start-Sleep -Seconds 2
        }
      } catch { }
    }
    
    # Check for remaining objects
    $finalObjectsCmd = @("s3api","list-objects-v2","--bucket",$BucketName,"--region",$bucketRegion,"--max-items","1","--output","json")
    if ($AwsProfile) { $finalObjectsCmd += @("--profile", $AwsProfile) }
    $finalObjectsResp = & aws $finalObjectsCmd 2>&1
    if ($LASTEXITCODE -eq 0 -and $finalObjectsResp) {
      try {
        $finalObjectsObj = $finalObjectsResp | ConvertFrom-Json
        if ($finalObjectsObj.Contents -and $finalObjectsObj.Contents.Count -gt 0) {
          Write-Host "      Warning: Bucket still has objects. Retrying object deletion..." -ForegroundColor Yellow
          $finalCheckPassed = $false
        }
      } catch { }
    }
    
    $ErrorActionPreference = $oldEA
    
    if (-not $finalCheckPassed) {
      Write-Host "      Bucket verification failed - objects still present. Attempting aggressive cleanup..." -ForegroundColor Yellow
      $ErrorActionPreference = "SilentlyContinue"
      $aggressiveCmd = @("s3","rm","s3://$BucketName","--recursive","--region",$bucketRegion)
      if ($AwsProfile) { $aggressiveCmd += @("--profile", $AwsProfile) }
      & aws $aggressiveCmd 2>&1 | Out-Null
      Start-Sleep -Seconds 3
      $ErrorActionPreference = $oldEA
    }

    # Delete the bucket
    Write-Host "    Attempting bucket deletion..." -ForegroundColor Cyan
    $ErrorActionPreference = "SilentlyContinue"
    $deleteCmd = @("s3api","delete-bucket","--bucket",$BucketName,"--region",$bucketRegion)
    if ($AwsProfile) { $deleteCmd += @("--profile", $AwsProfile) }
    $deleteResult = & aws $deleteCmd 2>&1
    $deleteExitCode = $LASTEXITCODE
    $ErrorActionPreference = $oldEA
    
    if ($deleteExitCode -eq 0) {
      Write-Host "    [OK] Successfully deleted bucket: $BucketName" -ForegroundColor Green
      return $true
    } else {
      Write-Host "    [FAIL] Failed to delete bucket: $BucketName" -ForegroundColor Red
      $errorText = if ($deleteResult) { $deleteResult | Out-String -Width 200 } else { "No error output captured" }
      Write-Host "      AWS CLI exit code: $deleteExitCode" -ForegroundColor Red
      Write-Host "      Error output:" -ForegroundColor Red
      Write-Host "      $errorText" -ForegroundColor Red
      
      # Fallback: try 'aws s3 rb --force' which sometimes succeeds when s3api delete-bucket does not emit details
      Write-Host "      Attempting fallback deletion with 'aws s3 rb --force'..." -ForegroundColor Yellow
      $oldEA2 = $ErrorActionPreference
      $ErrorActionPreference = "SilentlyContinue"
      $rbCmd = @("s3","rb","s3://$BucketName","--force","--region",$bucketRegion)
      if ($AwsProfile) { $rbCmd += @("--profile",$AwsProfile) }
      $rbOut = & aws $rbCmd 2>&1
      $rbExitCode = $LASTEXITCODE
      $ErrorActionPreference = $oldEA2
      if ($rbExitCode -eq 0) {
        Write-Host "    [OK] Fallback 's3 rb --force' removed bucket: $BucketName" -ForegroundColor Green
        return $true
      } else {
        Write-Host "    [FAIL] Fallback deletion also failed (exit code: $rbExitCode)." -ForegroundColor Red
        $rbErrorText = if ($rbOut) { $rbOut | Out-String -Width 200 } else { "No error output captured" }
        Write-Host "      Fallback error output:" -ForegroundColor Red
        Write-Host "      $rbErrorText" -ForegroundColor Red
        return $false
      }
    }
  }

  # Discover all buckets matching our patterns
  Write-Host "  Discovering S3 buckets with prefix: $stackPrefix" -ForegroundColor Cyan
  $allBuckets = @()
  
  try {
    $oldEA = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    $listCmd = @("s3api","list-buckets","--output","json")
    if ($AwsProfile) { $listCmd += @("--profile", $AwsProfile) }
    $bucketsJson = & aws $listCmd 2>&1
    $ErrorActionPreference = $oldEA
    
    if ($LASTEXITCODE -eq 0 -and $bucketsJson) {
      $bucketsObj = $bucketsJson | ConvertFrom-Json
      foreach ($bucket in $bucketsObj.Buckets) {
        $bucketName = $bucket.Name
        # Match buckets that start with our prefix
        if (Test-ResourceMatch -Value $bucketName -Prefixes $resourcePrefixes -StartsWith) {
          $allBuckets += $bucketName
        }
      }
    }
  } catch {
    Write-Host "  Warning: Could not list all buckets: $_" -ForegroundColor Yellow
  }

  # Also check for specific known buckets
  $knownBuckets = @(
    "$Project-$Environment-faqs",
    "$Project-$Environment-artifacts-$Account-$Region",
    "cdk-hnb659fds-assets-$Account-$Region"
  )
  
  # Try to get artifacts bucket from SSM
  try {
    $paramName = "/connect/$Project/$Environment/artifacts/bucket"
    $oldEA = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    if ($AwsProfile) {
      $paramJson = aws ssm get-parameter --name $paramName --with-decryption --region $Region --profile $AwsProfile --output json 2>&1
    } else {
      $paramJson = aws ssm get-parameter --name $paramName --with-decryption --region $Region --output json 2>&1
    }
    $ErrorActionPreference = $oldEA
    if ($LASTEXITCODE -eq 0 -and $paramJson) {
      $paramObj = Safe-FromJson -Json $paramJson
      if ($paramObj -and $paramObj.Parameter -and $paramObj.Parameter.Value) {
      $artifactsBucketName = $paramObj.Parameter.Value
        if ($artifactsBucketName -and $allBuckets -notcontains $artifactsBucketName) {
          $allBuckets += $artifactsBucketName
        }
      }
    }
  } catch { }

  # Add known buckets if not already in list
  foreach ($kb in $knownBuckets) {
    if ($allBuckets -notcontains $kb) {
      $allBuckets += $kb
    }
  }

  # Also run the pipeline buckets cleanup script for pipeline-specific buckets
  $cleanupScript = Join-Path $PSScriptRoot "cleanup-pipeline-buckets.ps1"
  if (Test-Path $cleanupScript) {
    Write-Host "  Running pipeline bucket cleanup script..." -ForegroundColor Yellow
    $oldErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
      & $cleanupScript -Project $Project -Environment $Environment -AwsProfile $AwsProfile -Region $Region -Force 2>&1 | Out-Null
    } catch { }
    $ErrorActionPreference = $oldErrorAction
  }

  # Remove duplicates and process all buckets
  $allBuckets = $allBuckets | Select-Object -Unique
  
  if ($allBuckets.Count -gt 0) {
    Write-Host "  Found $($allBuckets.Count) S3 bucket(s) to delete:" -ForegroundColor Yellow
    foreach ($bucket in $allBuckets) {
      Write-Host "    - $bucket" -ForegroundColor Gray
    }
    Write-Host ""
    
    $successCount = 0
    $failCount = 0
    
    foreach ($bucket in $allBuckets) {
      $success = Remove-S3BucketCompletely -BucketName $bucket
      if ($success) {
        $successCount++
      } else {
        $failCount++
      }
      Write-Host ""
    }
    
    Write-Host "  S3 Bucket Cleanup Summary:" -ForegroundColor Cyan
    Write-Host "    Successfully deleted: $successCount" -ForegroundColor Green
    Write-Host "    Failed: $failCount" -ForegroundColor $(if ($failCount -gt 0) { "Red" } else { "Green" })
  } else {
    Write-Host "  [OK] No S3 buckets found with prefix: $stackPrefix" -ForegroundColor Green
  }
} catch {
  Write-Host "  Error during S3 bucket cleanup: $_" -ForegroundColor Red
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

if ($RemoveServiceLinkedRoles) {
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
} else {
  Write-Host "Skipping final Lex service-linked role cleanup (RemoveServiceLinkedRoles disabled)." -ForegroundColor Gray
}

# Final verification: Check for any remaining resources that could block a clean deploy
Write-Host ""
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Final Verification" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# Check for remaining Connect instances
Write-Host "Verifying Connect instance deletion..." -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  
  if ($AwsProfile) {
    $instancesJson = aws connect list-instances --region $Region --profile $AwsProfile --output json 2>&1
  } else {
    $instancesJson = aws connect list-instances --region $Region --output json 2>&1
  }
  
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $instancesJson) {
    $instancesObj = $instancesJson | ConvertFrom-Json
    $remainingInstances = @()
    foreach ($instance in $instancesObj.InstanceSummaryList) {
      if (($instance.InstanceAlias -eq $instanceAlias) -or ($instance.InstanceAlias -like "$instanceAlias*")) {
        $remainingInstances += $instance
      }
    }
    
    if ($remainingInstances.Count -gt 0) {
      Write-Host "  [WARNING] Found $($remainingInstances.Count) Connect instance(s) still remaining:" -ForegroundColor Yellow
      foreach ($instance in $remainingInstances) {
        Write-Host "    - Instance ID: $($instance.Id), Status: $($instance.InstanceStatus)" -ForegroundColor Yellow
        Write-Host "      This may block a clean deploy. Instance deletion is asynchronous and may take time." -ForegroundColor Yellow
      }
    } else {
      Write-Host "  [OK] No Connect instances found with alias: $instanceAlias" -ForegroundColor Green
    }
  }
} catch {
  Write-Host "  Warning: Could not verify Connect instance deletion: $_" -ForegroundColor Yellow
}

# Check for remaining stacks
Write-Host "Verifying stack deletion..." -ForegroundColor Cyan
$finalStacks = Get-CloudFormationStacksByPrefix -Prefix $stackPrefix
if ($finalStacks.Count -gt 0) {
  Write-Host "  [WARNING] Found $($finalStacks.Count) stack(s) still remaining:" -ForegroundColor Yellow
  foreach ($stackName in $finalStacks) {
    Write-Host "    - $stackName" -ForegroundColor Yellow
  }
  Write-Host "  These stacks may block a clean deploy. Check CloudFormation console for details." -ForegroundColor Yellow
} else {
  Write-Host "  [OK] No stacks found with prefix: $stackPrefix" -ForegroundColor Green
}

# Check for remaining SSM parameters
Write-Host "Verifying SSM parameter cleanup..." -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  $pathPrefix = "/connect/$Project/$Environment"
  $args = @("ssm","get-parameters-by-path","--path",$pathPrefix,"--recursive","--max-results","10","--region",$Region,"--output","json")
  if ($AwsProfile) { $args += @("--profile",$AwsProfile) }
  $resp = & aws $args 2>&1
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $resp) {
    $obj = $resp | ConvertFrom-Json
    if ($obj.Parameters -and $obj.Parameters.Count -gt 0) {
      Write-Host "  [WARNING] Found $($obj.Parameters.Count) remaining SSM parameter(s) under $pathPrefix" -ForegroundColor Yellow
      Write-Host "  These may not block deployment but should be cleaned up manually if needed." -ForegroundColor Yellow
    } else {
      Write-Host "  [OK] No SSM parameters found under: $pathPrefix" -ForegroundColor Green
    }
  } else {
    Write-Host "  [OK] No SSM parameters found or path does not exist" -ForegroundColor Green
  }
} catch {
  Write-Host "  Warning: Could not verify SSM parameter cleanup: $_" -ForegroundColor Yellow
}

# Check for remaining S3 buckets
Write-Host "Verifying S3 bucket cleanup..." -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  $listCmd = @("s3api","list-buckets","--output","json")
  if ($AwsProfile) { $listCmd += @("--profile", $AwsProfile) }
  $bucketsJson = & aws $listCmd 2>&1
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $bucketsJson) {
    $bucketsObj = $bucketsJson | ConvertFrom-Json
    $remainingBuckets = @()
    foreach ($bucket in $bucketsObj.Buckets) {
      if (Test-ResourceMatch -Value $bucket.Name -Prefixes $resourcePrefixes -StartsWith) {
        $remainingBuckets += $bucket.Name
      }
    }
    
    if ($remainingBuckets.Count -gt 0) {
      Write-Host "  [WARNING] Found $($remainingBuckets.Count) remaining S3 bucket(s):" -ForegroundColor Yellow
      foreach ($bucket in $remainingBuckets) {
        Write-Host "    - $bucket" -ForegroundColor Yellow
      }
      Write-Host "  These may block deployment. You may need to manually empty and delete them." -ForegroundColor Yellow
    } else {
      Write-Host "  [OK] No S3 buckets found with prefix: $stackPrefix" -ForegroundColor Green
    }
  }
} catch {
  Write-Host "  Warning: Could not verify S3 bucket cleanup: $_" -ForegroundColor Yellow
}

# Check for remaining CloudWatch Log Groups
Write-Host "Verifying CloudWatch Log Groups cleanup..." -ForegroundColor Cyan
try {
  $oldErrorAction = $ErrorActionPreference
  $ErrorActionPreference = "SilentlyContinue"
  $projectEnvSlash = "$Project/$Environment"
  $projectEnvDash = "$Project-$Environment"
  $verifyCmd = @("logs","describe-log-groups","--region",$Region,"--output","json","--max-items","10")
  if ($AwsProfile) { $verifyCmd += @("--profile", $AwsProfile) }
  $logGroupsJson = & aws $verifyCmd 2>&1
  $ErrorActionPreference = $oldErrorAction
  
  if ($LASTEXITCODE -eq 0 -and $logGroupsJson) {
    try {
      $logGroupsObj = $logGroupsJson | ConvertFrom-Json
      $remainingLogGroups = @()
      foreach ($lg in $logGroupsObj.logGroups) {
        $lgName = $lg.logGroupName
        if (
          (Test-ResourceMatch -Value $lgName -Prefixes $resourcePrefixes) -or
          ($lgName -like "/aws/connect/$projectEnvSlash/*") -or
          ($lgName -like "/aws/connect/$projectEnvDash/*") -or
          ($lgName -like "/aws/lambda/$projectEnvDash-*") -or
          ($lgName -like "/aws/lambda/$projectEnvDash-*/*")
        ) {
          $remainingLogGroups += $lgName
        }
      }
      
      if ($remainingLogGroups.Count -gt 0) {
        Write-Host "  [WARNING] Found $($remainingLogGroups.Count) remaining CloudWatch Log Group(s):" -ForegroundColor Yellow
        foreach ($lg in $remainingLogGroups) {
          Write-Host "    - $lg" -ForegroundColor Yellow
        }
        Write-Host "  These may not block deployment but consume storage. Delete manually if needed." -ForegroundColor Yellow
      } else {
        Write-Host "  [OK] No CloudWatch Log Groups found matching patterns for: $stackPrefix" -ForegroundColor Green
      }
    } catch {
      Write-Host "  Warning: Could not parse log groups response: $_" -ForegroundColor Yellow
    }
  }
} catch {
  Write-Host "  Warning: Could not verify CloudWatch Log Groups cleanup: $_" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Teardown completed." -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Wait a few minutes for asynchronous deletions (Connect instances, etc.) to complete" -ForegroundColor Gray
Write-Host "  2. Run deploy.ps1 to perform a clean deployment" -ForegroundColor Gray
Write-Host "  3. If any resources remain, check the warnings above and clean them up manually" -ForegroundColor Gray
Write-Host ""
