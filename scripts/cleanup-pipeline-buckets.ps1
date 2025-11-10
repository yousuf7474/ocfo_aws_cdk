param(
  [Alias('Profile')][string]$AwsProfile = $env:AWS_PROFILE,
  [string]$Region = "us-east-1",
  [string]$Project = $env:PROJECT,
  [string]$Environment = $env:ENVIRONMENT,
  [switch]$Force
)

# Use Continue instead of Stop so errors don't halt the script
# The calling script (destroy.ps1) will handle overall error reporting
$ErrorActionPreference = "Continue"

if (-not [string]::IsNullOrWhiteSpace($AwsProfile)) { $AwsProfile = $AwsProfile.Trim() } else { $AwsProfile = $null }
if ($AwsProfile -and $AwsProfile.StartsWith('-')) {
  Write-Host "Warning: Ignoring invalid AWS profile value '$AwsProfile'." -ForegroundColor Yellow
  $AwsProfile = $null
}
if ($env:AWS_PROFILE) {
  $env:AWS_PROFILE = $env:AWS_PROFILE.Trim()
  if ($env:AWS_PROFILE.StartsWith('-')) {
    Write-Host "Warning: Detected invalid AWS_PROFILE environment value '$($env:AWS_PROFILE)'. Clearing it." -ForegroundColor Yellow
    Remove-Item Env:AWS_PROFILE -ErrorAction SilentlyContinue
  }
}
if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
if (-not $env:AWS_REGION -and $Region) { $env:AWS_REGION = $Region }
if (-not $env:AWS_DEFAULT_REGION -and $Region) { $env:AWS_DEFAULT_REGION = $Region }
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
  if (-not $hasProfile -and -not [string]::IsNullOrWhiteSpace($profileValue)) {
    $profileValue = $profileValue.Trim()
    if ($profileValue -and -not ($profileValue.StartsWith("-"))) {
      $finalArgs += @("--profile", $profileValue)
    }
  }
  & $awsExe @finalArgs
}

# Validate required parameters
if ([string]::IsNullOrEmpty($Project)) {
  Write-Host "Error: PROJECT parameter is required or must be set in environment variable `$env:PROJECT" -ForegroundColor Red
  exit 1
}

if ([string]::IsNullOrEmpty($Environment)) {
  Write-Host "Error: ENVIRONMENT parameter is required or must be set in environment variable `$env:ENVIRONMENT" -ForegroundColor Red
  exit 1
}

Write-Host "Locating pipeline artifacts bucket(s) only (no app buckets)" -ForegroundColor Cyan

# Helper: write delete request JSON without BOM and call AWS CLI via file:// URI
function Invoke-DeleteBatch {
  param(
    [string]$BucketName,
    [array]$Batch
  )
  $deleteRequest = @{ Objects = $Batch }
  $deleteRequestJson = $deleteRequest | ConvertTo-Json -Compress -Depth 10
  $tempFile = [System.IO.Path]::GetTempFileName()
  try {
    $utf8NoBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($tempFile, $deleteRequestJson, $utf8NoBom)

    # Use raw Windows path; AWS CLI accepts file://C:\path\file.json
    $fileUri = "file://$tempFile"

    return (aws s3api delete-objects --bucket $BucketName --delete $fileUri --region $Region --output json 2>&1)
  } finally {
    if (Test-Path $tempFile) { Remove-Item $tempFile -Force -ErrorAction SilentlyContinue }
  }
}

# Function to empty a bucket
function Remove-S3BucketContents {
  param([string]$BucketName)
  
  Write-Host "Emptying bucket: $BucketName" -ForegroundColor Yellow
  
  # Remove all object versions (including delete markers) with pagination
  try {
    $hasMoreVersions = $true
    $versionKeyMarker = $null
    $versionIdMarker = $null
    
    while ($hasMoreVersions) {
      $cmd = "aws s3api list-object-versions --bucket $BucketName --region $Region --output json"
      if ($AwsProfile) { $cmd += " --profile `"$AwsProfile`"" }
      if ($versionKeyMarker) {
        $cmd += " --key-marker `"$versionKeyMarker`""
      }
      if ($versionIdMarker) {
        $cmd += " --version-id-marker `"$versionIdMarker`""
      }
      
      $versions = Invoke-Expression $cmd 2>&1
      if ($LASTEXITCODE -ne 0) {
        break
      }
      
      if ($versions) {
        $versionsObj = $versions | ConvertFrom-Json
        
        # Delete delete markers in batches
        if ($versionsObj.DeleteMarkers -and $versionsObj.DeleteMarkers.Count -gt 0) {
          Write-Host "    Found $($versionsObj.DeleteMarkers.Count) delete marker(s) to remove..." -ForegroundColor Gray
          $deleteObjects = @()
          foreach ($marker in $versionsObj.DeleteMarkers) {
            $deleteObjects += @{Key = $marker.Key; VersionId = $marker.VersionId}
          }
          
          # Delete in batches of 1000 (AWS limit)
          for ($i = 0; $i -lt $deleteObjects.Count; $i += 1000) {
            $batch = $deleteObjects[$i..([Math]::Min($i + 999, $deleteObjects.Count - 1))]
            $deleteResult = Invoke-DeleteBatch -BucketName $BucketName -Batch $batch
            if ($LASTEXITCODE -ne 0) {
              Write-Host "    Warning: Error deleting delete markers: $deleteResult" -ForegroundColor Yellow
            } else {
              try {
                $resultObj = $deleteResult | ConvertFrom-Json
                if ($resultObj.Errors -and $resultObj.Errors.Count -gt 0) {
                  Write-Host "    Warning: Some delete markers failed to delete: $($resultObj.Errors.Count) error(s)" -ForegroundColor Yellow
                  foreach ($errItem in $resultObj.Errors) {
                    Write-Host "      - Key: $($errItem.Key), Code: $($errItem.Code), Message: $($errItem.Message)" -ForegroundColor DarkYellow
                  }
                } else {
                  Write-Host "    Successfully deleted $($batch.Count) delete marker(s)" -ForegroundColor Green
                }
              } catch {
                Write-Host "    Warning: Could not parse delete response: $_" -ForegroundColor Yellow
              }
            }
          }
        }
        
        # Delete object versions in batches
        if ($versionsObj.Versions -and $versionsObj.Versions.Count -gt 0) {
          Write-Host "    Found $($versionsObj.Versions.Count) object version(s) to remove..." -ForegroundColor Gray
          $deleteObjects = @()
          foreach ($version in $versionsObj.Versions) {
            $deleteObjects += @{Key = $version.Key; VersionId = $version.VersionId}
          }
          
          # Delete in batches of 1000 (AWS limit)
          for ($i = 0; $i -lt $deleteObjects.Count; $i += 1000) {
            $batch = $deleteObjects[$i..([Math]::Min($i + 999, $deleteObjects.Count - 1))]
            $deleteResult = Invoke-DeleteBatch -BucketName $BucketName -Batch $batch
            if ($LASTEXITCODE -ne 0) {
              Write-Host "    Warning: Error deleting object versions: $deleteResult" -ForegroundColor Yellow
            } else {
              try {
                $resultObj = $deleteResult | ConvertFrom-Json
                if ($resultObj.Errors -and $resultObj.Errors.Count -gt 0) {
                  Write-Host "    Warning: Some object versions failed to delete: $($resultObj.Errors.Count) error(s)" -ForegroundColor Yellow
                  foreach ($errItem in $resultObj.Errors) {
                    Write-Host "      - Key: $($errItem.Key), Code: $($errItem.Code), Message: $($errItem.Message)" -ForegroundColor DarkYellow
                  }
                } else {
                  Write-Host "    Successfully deleted $($batch.Count) object version(s)" -ForegroundColor Green
                }
              } catch {
                Write-Host "    Warning: Could not parse delete response: $_" -ForegroundColor Yellow
              }
            }
          }
        }
        
        # Check if there are more versions to process
        $hasMoreVersions = $versionsObj.IsTruncated
        if ($hasMoreVersions) {
          $versionKeyMarker = $versionsObj.NextKeyMarker
          $versionIdMarker = $versionsObj.NextVersionIdMarker
        }
      } else {
        $hasMoreVersions = $false
      }
    }
  } catch {
    # Check if error is due to bucket not existing or access denied vs other errors
    if ($_ -match "NoSuchBucket|AccessDenied") {
      Write-Host "  No versions found or error listing versions: $_" -ForegroundColor Yellow
    } else {
      Write-Host "  Error listing versions: $_" -ForegroundColor Gray
    }
  }
  
  # Remove all objects (for non-versioned buckets or remaining objects) with pagination
  try {
    $hasMoreObjects = $true
    $continuationToken = $null
    
    while ($hasMoreObjects) {
      $cmd = "aws s3api list-objects-v2 --bucket $BucketName --region $Region --output json"
      if ($AwsProfile) { $cmd += " --profile `"$AwsProfile`"" }
      if ($continuationToken) {
        $cmd += " --continuation-token `"$continuationToken`""
      }
      
      $objects = Invoke-Expression $cmd 2>&1
      if ($LASTEXITCODE -ne 0) {
        break
      }
      
      if ($objects) {
        $objectsObj = $objects | ConvertFrom-Json
        
        if ($objectsObj.Contents -and $objectsObj.Contents.Count -gt 0) {
          # Delete in batches of 1000 (AWS limit)
          for ($i = 0; $i -lt $objectsObj.Contents.Count; $i += 1000) {
            $batch = $objectsObj.Contents[$i..([Math]::Min($i + 999, $objectsObj.Contents.Count - 1))]
            $deleteRequest = @{
              Objects = $batch | ForEach-Object { @{Key = $_.Key} }
            }
            $deleteRequestJson = $deleteRequest | ConvertTo-Json -Compress
          aws s3api delete-objects --bucket $BucketName --delete $deleteRequestJson --region $Region 2>&1 | Out-Null
          }
        }
        
        # Check if there are more objects to process
        $hasMoreObjects = $objectsObj.IsTruncated
        if ($hasMoreObjects) {
          $continuationToken = $objectsObj.NextContinuationToken
        }
      } else {
        $hasMoreObjects = $false
      }
    }
  } catch {
    Write-Host "  No objects found or error listing objects: $_" -ForegroundColor Gray
  }
  
  # Also use s3 rm as a fallback to ensure current objects are deleted
  # Note: s3 rm doesn't delete versions, only current objects
  try {
    Write-Host "  Performing final cleanup of current objects..." -ForegroundColor Gray
    $rmResult = aws s3 rm "s3://$BucketName" --recursive --region $Region 2>&1
    if ($LASTEXITCODE -ne 0 -and $rmResult -notmatch "does not exist|NoSuchBucket") {
      Write-Host "  Warning during recursive delete: $rmResult" -ForegroundColor Yellow
    }
  } catch {
    Write-Host "  Error during recursive delete: $_" -ForegroundColor Gray
  }
  
  # Give AWS a moment to propagate deletions
  Start-Sleep -Seconds 2
  
  Write-Host "  Bucket emptying completed" -ForegroundColor Green
}

# Function to check for bucket deletion blockers
function Get-S3BucketDeletionBlockers {
  param([string]$BucketName)
  
  $blockers = @()
  
  # Check for replication configuration
  try {
    $replication = aws s3api get-bucket-replication --bucket $BucketName --region $Region 2>&1
    if ($LASTEXITCODE -eq 0 -and $replication) {
      $blockers += "Replication configuration exists"
    }
  } catch {
    # No replication is fine
  }
  
  # Check for lifecycle configuration
  try {
    $lifecycle = aws s3api get-bucket-lifecycle-configuration --bucket $BucketName --region $Region 2>&1
    if ($LASTEXITCODE -eq 0 -and $lifecycle) {
      $lifecycleObj = $lifecycle | ConvertFrom-Json
      if ($lifecycleObj.Rules) {
        $blockers += "Lifecycle configuration exists"
      }
    }
  } catch {
    # No lifecycle is fine
  }
  
  return $blockers
}

# Function to verify bucket is empty
function Test-S3BucketEmpty {
  param([string]$BucketName)
  
  Write-Host "  Verifying bucket is empty..." -ForegroundColor Yellow
  
  try {
    # Check for object versions (including delete markers)
    $versions = aws s3api list-object-versions --bucket $BucketName --region $Region --output json 2>&1
    if ($LASTEXITCODE -eq 0 -and $versions) {
      try {
        $versionsObj = $versions | ConvertFrom-Json
        $versionCount = 0
        $markerCount = 0
        
        if ($versionsObj.Versions) { $versionCount = $versionsObj.Versions.Count }
        if ($versionsObj.DeleteMarkers) { $markerCount = $versionsObj.DeleteMarkers.Count }
        
        if ($versionCount -gt 0 -or $markerCount -gt 0) {
          Write-Host "  Warning: Bucket still contains $versionCount version(s) and $markerCount delete marker(s)" -ForegroundColor Yellow
          Write-Host "  Attempting to retry deletion..." -ForegroundColor Yellow
          # Retry emptying one more time
          Remove-S3BucketContents -BucketName $BucketName
          # Check again after retry
          Start-Sleep -Seconds 3
          $versionsRetry = aws s3api list-object-versions --bucket $BucketName --region $Region --output json 2>&1
          if ($LASTEXITCODE -eq 0) {
            $versionsRetryObj = $versionsRetry | ConvertFrom-Json
            $versionCountRetry = 0
            $markerCountRetry = 0
            if ($versionsRetryObj.Versions) { $versionCountRetry = $versionsRetryObj.Versions.Count }
            if ($versionsRetryObj.DeleteMarkers) { $markerCountRetry = $versionsRetryObj.DeleteMarkers.Count }
            if ($versionCountRetry -gt 0 -or $markerCountRetry -gt 0) {
              Write-Host "  Warning: Bucket still has $versionCountRetry version(s) and $markerCountRetry delete marker(s) after retry" -ForegroundColor Red
              Write-Host "  You may need to manually empty the bucket via AWS Console or use:" -ForegroundColor Yellow
              Write-Host "    aws s3api delete-objects --bucket $BucketName --delete file://delete-all.json" -ForegroundColor Gray
              return $false
            }
          }
        }
      } catch {
        # If we can't parse, assume it's empty or try to proceed
        Write-Host "  Warning: Could not parse version listing, proceeding with verification..." -ForegroundColor Yellow
      }
    } elseif ($LASTEXITCODE -ne 0 -and $versions -match "NoSuchBucket|AccessDenied") {
      Write-Host "  Bucket does not exist or access denied, skipping verification" -ForegroundColor Yellow
      return $false
    }
    
    # Check for regular objects
    $objects = aws s3api list-objects-v2 --bucket $BucketName --region $Region --output json 2>&1
    if ($LASTEXITCODE -eq 0 -and $objects) {
      try {
        $objectsObj = $objects | ConvertFrom-Json
        if ($objectsObj.Contents -and $objectsObj.Contents.Count -gt 0) {
          Write-Host "  Warning: Bucket still contains $($objectsObj.Contents.Count) object(s)" -ForegroundColor Red
          return $false
        }
      } catch {
        # If we can't parse, assume empty
      }
    }
    
    Write-Host "  Bucket is empty" -ForegroundColor Green
    return $true
  } catch {
    Write-Host "  Warning: Could not verify bucket empty status: $_" -ForegroundColor Yellow
    # If verification fails, we'll still try to delete (might work)
    return $true
  }
}

# Function to delete a bucket
function Remove-S3Bucket {
  param([string]$BucketName)
  
  Write-Host "Deleting bucket: $BucketName" -ForegroundColor Cyan
  
  # Verify bucket is empty first
  $isEmpty = Test-S3BucketEmpty -BucketName $BucketName
  if (-not $isEmpty) {
    Write-Host "  Warning: Bucket verification indicates it may not be empty" -ForegroundColor Yellow
    Write-Host "  Attempting deletion anyway (may succeed if verification had false positive)..." -ForegroundColor Yellow
    # Continue with deletion attempt - sometimes verification can be wrong due to eventual consistency
  }
  
  # Check for common deletion blockers
  $blockers = Get-S3BucketDeletionBlockers -BucketName $BucketName
  if ($blockers.Count -gt 0) {
    Write-Host "  Warning: Bucket has deletion blockers:" -ForegroundColor Yellow
    foreach ($blocker in $blockers) {
      Write-Host "    - $blocker" -ForegroundColor Yellow
    }
    Write-Host "  Attempting deletion anyway..." -ForegroundColor Yellow
  }
  
  try {
    $deleteResult = aws s3api delete-bucket --bucket $BucketName --region $Region 2>&1
    if ($LASTEXITCODE -eq 0) {
      Write-Host "  Bucket deleted successfully" -ForegroundColor Green
      return $true
    } else {
      Write-Host "  Failed to delete bucket. Error: $deleteResult" -ForegroundColor Red
      return $false
    }
  } catch {
    Write-Host "  Error deleting bucket: $_" -ForegroundColor Red
    return $false
  }
}

# Main execution
$__profText = if ([string]::IsNullOrWhiteSpace($AwsProfile)) { "<none>" } else { $AwsProfile }
Write-Host "Using profile: $__profText, Region: $Region" -ForegroundColor Cyan
Write-Host ""

# Build candidate list strictly from pipeline resources/parameters
$buckets = @()

# 1) From SSM parameter published by the pipeline stack
try {
  $paramName = "/connect/$Project/$Environment/pipeline/artifacts-bucket"
  $paramJson = aws ssm get-parameter --name $paramName --with-decryption --region $Region --output json 2>&1
  if ($LASTEXITCODE -eq 0 -and $paramJson) {
    $paramObj = $paramJson | ConvertFrom-Json
    $bucketFromParam = $paramObj.Parameter.Value
    if ($bucketFromParam -and $buckets -notcontains $bucketFromParam) {
      $buckets += $bucketFromParam
    }
  }
} catch { }

# 2) From CloudFormation: query the pipeline stack resources for S3 buckets
try {
  $pipelineStackName = "$Project-$Environment-pipeline"
  $resJson = aws cloudformation list-stack-resources --stack-name $pipelineStackName --region $Region --output json 2>&1
  if ($LASTEXITCODE -eq 0 -and $resJson) {
    $res = $resJson | ConvertFrom-Json
    foreach ($r in $res.StackResourceSummaries) {
      if ($r.ResourceType -eq "AWS::S3::Bucket") {
        $bn = $r.PhysicalResourceId
        if ($bn -and $buckets -notcontains $bn) { $buckets += $bn }
      }
    }
  }
} catch { }

# 3) As a last resort, search all buckets but include only ones that clearly look like pipeline buckets
#    (avoid app buckets such as '<project>-<env>-artifacts-*' or '<project>-<env>-faqs')
try {
  $allJson = aws s3api list-buckets --output json 2>&1
  if ($LASTEXITCODE -eq 0 -and $allJson) {
    $allObj = $allJson | ConvertFrom-Json
    foreach ($b in $allObj.Buckets) {
      $name = $b.Name
      if (-not $name) { continue }
      $isProjectScoped = $name -like "$Project-$Environment*"
      $looksLikePipeline = ($name -match "pipeline" -or $name -match "\b-p-\b" -or $name -match "pipelineartifacts")
      $isClearlyAppBucket = ($name -match "-artifacts-" -or $name -match "-faqs$" -or $name -match "-faqs-")
      if ($isProjectScoped -and $looksLikePipeline -and -not $isClearlyAppBucket) {
        if ($buckets -notcontains $name) { $buckets += $name }
      }
    }
  }
} catch { }

# Deduplicate any overlaps and explicitly exclude known app buckets
$buckets = $buckets | Where-Object { $_ } | Select-Object -Unique
$buckets = $buckets | Where-Object { ($_ -notmatch "-artifacts-") -and ($_ -notmatch "-faqs$") -and ($_ -notmatch "-faqs-") }

if ($buckets.Count -eq 0) {
  Write-Host "No pipeline artifacts buckets found for $Project-$Environment" -ForegroundColor Yellow
  exit 0
}

Write-Host "Found $($buckets.Count) pipeline artifacts bucket(s):" -ForegroundColor Cyan
foreach ($bucket in $buckets) {
  Write-Host "  - $bucket" -ForegroundColor Gray
}
Write-Host ""

# Confirm before proceeding (unless Force flag is set)
if (-not $Force) {
  $confirmation = Read-Host "Do you want to delete these $($buckets.Count) bucket(s)? (yes/no)"
  if ($confirmation -ne "yes") {
    Write-Host "Cleanup cancelled." -ForegroundColor Yellow
    exit 0
  }
} else {
  Write-Host "Force flag set - proceeding without confirmation" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Starting cleanup of $($buckets.Count) S3 buckets..." -ForegroundColor Cyan
Write-Host ""

$successCount = 0
$failCount = 0

foreach ($bucket in $buckets) {
  Write-Host "Processing: $bucket" -ForegroundColor White
  Write-Host "-------------------" -ForegroundColor White
  
  # Check if bucket exists
  aws s3api head-bucket --bucket $bucket --region $Region 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  Bucket does not exist or is not accessible, skipping..." -ForegroundColor Yellow
    $failCount++
    Write-Host ""
    continue
  }
  
  try {
    # Step 1: Empty the bucket
    Remove-S3BucketContents -BucketName $bucket
    
    # Step 2: Delete the bucket
    $deleted = Remove-S3Bucket -BucketName $bucket
    
    if ($deleted) {
      $successCount++
    } else {
      $failCount++
    }
  } catch {
    Write-Host "  Error processing bucket: $_" -ForegroundColor Red
    $failCount++
  }
  
  Write-Host ""
}

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Cleanup Summary:" -ForegroundColor Cyan
Write-Host "  Successfully processed: $successCount" -ForegroundColor Green
Write-Host "  Failed/Skipped: $failCount" -ForegroundColor $(if ($failCount -gt 0) { "Red" } else { "Green" })
Write-Host "===========================================" -ForegroundColor Cyan

# Exit with non-zero code if any buckets failed, but don't throw exception
# This allows the calling script to continue even if some buckets fail
if ($failCount -gt 0) {
  exit 1
} else {
  exit 0
}
