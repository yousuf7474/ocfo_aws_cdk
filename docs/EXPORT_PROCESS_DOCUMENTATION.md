# Export Process Documentation

## Overview

The `main.py` script orchestrates a comprehensive export pipeline that extracts all AWS resources from a target account and organizes them into CDK-compatible formats. This documentation explains the export process, file organization, and how to move exported files to the `resources/` folder after successful export.

---

## Export Pipeline Execution

### Running the Export

Execute the export pipeline using:

```bash
python export_scripts/main.py --profile <aws-profile> --region <aws-region>
```

**Common Options:**
- `--profile`: AWS profile name (default: `ocfo_test`)
- `--region`: AWS region (default: `us-east-1`)
- `--lex-version`: Specific Lex bot version to export (optional)
- `--ssm-version`: SSM parameter version label (default: `latest`)
- `--dry-run-replacements`: Test ARN replacements without modifying files

**Example:**
```bash
python export_scripts/main.py --profile ocfo_test --region us-east-1
```

### Export Process Steps

The pipeline executes the following steps in order:

1. **Clean Export Directories** - Removes prior exports for a fresh start
2. **Export Lex Bots** - Exports Lex V2 bot definitions
3. **Export Connect Resources** - Exports flows, modules, queues, prompts, hours, routing profiles
4. **Build Lex Bot IAM Mapping** - Maps Lex bots to IAM roles
5. **Build Lex Code Hook Mappings** - Maps Lex bots to Lambda functions
6. **Export Lambda Functions** - Exports Lambda code and configuration
7. **Generate Lambda Requirements** - Creates requirements.txt files for Python Lambdas
8. **Export DynamoDB Tables** - Exports table schemas and configurations
9. **Export Bedrock Knowledge Bases** - Exports KB configurations
10. **Export VPC Configurations** - Exports VPC configs for Lambdas and Lex bots
11. **Export QIC Configurations** - Exports Amazon Q in Connect configurations
12. **Build Flow/Module/Lex/KB Mappings** - Creates comprehensive dependency mappings
13. **Generate ARN → SSM Mappings** - Creates ARN to SSM parameter path mappings
14. **Replace ARNs with SSM References** - Creates replaced copies with SSM dynamic references
15. **Clean Up Unused Lambdas** - Removes Lambda functions not referenced in Connect/Lex
16. **Validate IAM Exports** - Validates IAM role exports

---

## Export Directory Structure

After running `main.py`, resources are organized in the following structure:

```
export_scripts/
├── resources/                          # Exported resources (temporary location)
│   ├── connect/                       # Amazon Connect resources
│   │   └── instances/
│   │       └── <instance-alias>/
│   │           ├── manifest.json      # CDK contract
│   │           ├── _export_map.json  # ID → Logical name mappings
│   │           ├── inventory.json    # Resource inventory
│   │           ├── flows/             # Contact flows
│   │           ├── contact_flow_modules/  # Flow modules
│   │           ├── queues/           # Queues
│   │           ├── prompts/          # Prompts
│   │           ├── hours_of_operation/  # Hours of operation
│   │           ├── routing_profiles/  # Routing profiles
│   │           └── connect_assets/    # Audio files
│   ├── lexbots/                       # Lex bot exports
│   │   └── <bot-name>/
│   │       ├── export.zip            # Authoritative export
│   │       └── expanded/             # Human-readable JSON
│   ├── lambdas/                       # Lambda function exports
│   │   └── <function-name>/
│   │       ├── function.json         # Lambda configuration
│   │       ├── requirements.txt     # Python dependencies
│   │       └── src/                  # Source code
│   ├── bedrock_kb/                    # Bedrock Knowledge Base exports
│   │   └── <kb-name>/
│   │       ├── kb.json               # KB configuration
│   │       └── datasource_s3.json    # S3 data source config
│   ├── vpc_configs/                   # VPC configuration exports
│   ├── iam/                           # IAM role exports
│   └── qic/                           # QIC configuration exports
├── output/                            # Mapping and reference files
│   ├── flow_module_lex_bedrock_mappings.json  # Comprehensive mappings
│   ├── arn_ssm_mappings.json         # ARN → SSM parameter mappings
│   └── lex_code_hook_mappings.json   # Lex → Lambda mappings
├── dynamodb_exports/                  # DynamoDB table exports
│   └── <table-name>.json
└── flow_modules_queues_hoo_prompts_exports_replaced/  # Replaced exports with SSM refs
    └── <instance-alias>/
```

---

## Moving Exports to Resources Folder

After a successful export, you must move the exported files from `export_scripts/resources/` and `export_scripts/output/` to the main `resources/` folder at the repository root.

### Step-by-Step Process

#### 1. Verify Export Success

Check that the export completed without errors:
- Review console output for any failures
- Verify key directories exist:
  - `export_scripts/resources/connect/instances/`
  - `export_scripts/resources/lexbots/`
  - `export_scripts/resources/lambdas/`
  - `export_scripts/output/`

#### 2. Backup Current Resources (Optional but Recommended)

Before overwriting, backup the current `resources/` folder:

```powershell
# PowerShell
Copy-Item -Path "resources" -Destination "resources_backup_$(Get-Date -Format 'yyyyMMdd_HHmmss')" -Recurse
```

#### 3. Copy Connect Resources

Copy Connect instance resources:

```powershell
# PowerShell - Copy Connect resources
$sourceDir = "export_scripts\resources\connect"
$destDir = "resources\connect"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied Connect resources successfully"
} else {
    Write-Host "WARNING: Connect resources directory not found"
}
```

#### 4. Copy Lex Bot Resources

Copy Lex bot exports:

```powershell
# PowerShell - Copy Lex bots
$sourceDir = "export_scripts\resources\lexbots"
$destDir = "resources\lexbots"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied Lex bot resources successfully"
} else {
    Write-Host "WARNING: Lex bot resources directory not found"
}
```

#### 5. Copy Lambda Resources

Copy Lambda function exports:

```powershell
# PowerShell - Copy Lambdas
$sourceDir = "export_scripts\resources\lambdas"
$destDir = "resources\lambdas"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied Lambda resources successfully"
} else {
    Write-Host "WARNING: Lambda resources directory not found"
}
```

#### 6. Copy Bedrock Knowledge Base Resources

Copy Bedrock KB exports:

```powershell
# PowerShell - Copy Bedrock KBs
$sourceDir = "export_scripts\resources\bedrock_kb"
$destDir = "resources\bedrock_kb"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied Bedrock KB resources successfully"
} else {
    Write-Host "WARNING: Bedrock KB resources directory not found"
}
```

#### 7. Copy IAM Resources

Copy IAM role exports:

```powershell
# PowerShell - Copy IAM roles
$sourceDir = "export_scripts\resources\iam"
$destDir = "resources\iam"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied IAM resources successfully"
} else {
    Write-Host "WARNING: IAM resources directory not found"
}
```

#### 8. Copy VPC Configuration Resources

Copy VPC config exports:

```powershell
# PowerShell - Copy VPC configs
$sourceDir = "export_scripts\resources\vpc_configs"
$destDir = "resources\vpc_configs"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied VPC config resources successfully"
} else {
    Write-Host "WARNING: VPC config resources directory not found"
}
```

#### 9. Copy QIC Resources

Copy QIC configuration exports:

```powershell
# PowerShell - Copy QIC configs
$sourceDir = "export_scripts\resources\qic"
$destDir = "resources\qic"

if (Test-Path $sourceDir) {
    Copy-Item -Path "$sourceDir\*" -Destination $destDir -Recurse -Force
    Write-Host "Copied QIC resources successfully"
} else {
    Write-Host "WARNING: QIC resources directory not found"
}
```

#### 10. Copy Output Mapping Files

Copy mapping JSON files from `export_scripts/output/` to `resources/`:

```powershell
# PowerShell - Copy mapping files
$sourceDir = "export_scripts\output"
$destDir = "resources"

# Copy flow_module_lex_bedrock_mappings.json
if (Test-Path "$sourceDir\flow_module_lex_bedrock_mappings.json") {
    Copy-Item -Path "$sourceDir\flow_module_lex_bedrock_mappings.json" -Destination $destDir -Force
    Write-Host "Copied flow_module_lex_bedrock_mappings.json"
}

# Copy arn_ssm_mappings.json
if (Test-Path "$sourceDir\arn_ssm_mappings.json") {
    Copy-Item -Path "$sourceDir\arn_ssm_mappings.json" -Destination $destDir -Force
    Write-Host "Copied arn_ssm_mappings.json"
}

# Copy lex_code_hook_mappings.json
if (Test-Path "$sourceDir\lex_code_hook_mappings.json") {
    Copy-Item -Path "$sourceDir\lex_code_hook_mappings.json" -Destination $destDir -Force
    Write-Host "Copied lex_code_hook_mappings.json"
}
```

### Complete PowerShell Script

Here's a complete PowerShell script to automate the entire copy process:

```powershell
# Complete Export Copy Script
# Run this after successful export from main.py

$ErrorActionPreference = "Stop"

Write-Host "Starting export copy process..." -ForegroundColor Green

# Define source and destination directories
$exportScriptsDir = "export_scripts"
$resourcesDir = "resources"

# Directories to copy
$directoriesToCopy = @(
    @{Source = "resources\connect"; Dest = "connect"},
    @{Source = "resources\lexbots"; Dest = "lexbots"},
    @{Source = "resources\lambdas"; Dest = "lambdas"},
    @{Source = "resources\bedrock_kb"; Dest = "bedrock_kb"},
    @{Source = "resources\iam"; Dest = "iam"},
    @{Source = "resources\vpc_configs"; Dest = "vpc_configs"},
    @{Source = "resources\qic"; Dest = "qic"}
)

# Copy directories
foreach ($dir in $directoriesToCopy) {
    $sourcePath = Join-Path $exportScriptsDir $dir.Source
    $destPath = Join-Path $resourcesDir $dir.Dest
    
    if (Test-Path $sourcePath) {
        Write-Host "Copying $($dir.Source)..." -ForegroundColor Yellow
        if (-not (Test-Path $destPath)) {
            New-Item -ItemType Directory -Path $destPath -Force | Out-Null
        }
        Copy-Item -Path "$sourcePath\*" -Destination $destPath -Recurse -Force
        Write-Host "  ✓ Copied successfully" -ForegroundColor Green
    } else {
        Write-Host "  ⚠ WARNING: $sourcePath not found, skipping..." -ForegroundColor Yellow
    }
}

# Copy mapping files
Write-Host "`nCopying mapping files..." -ForegroundColor Yellow
$mappingFiles = @(
    "flow_module_lex_bedrock_mappings.json",
    "arn_ssm_mappings.json",
    "lex_code_hook_mappings.json"
)

foreach ($file in $mappingFiles) {
    $sourceFile = Join-Path $exportScriptsDir "output\$file"
    $destFile = Join-Path $resourcesDir $file
    
    if (Test-Path $sourceFile) {
        Copy-Item -Path $sourceFile -Destination $destFile -Force
        Write-Host "  ✓ Copied $file" -ForegroundColor Green
    } else {
        Write-Host "  ⚠ WARNING: $sourceFile not found" -ForegroundColor Yellow
    }
}

Write-Host "`nExport copy process completed!" -ForegroundColor Green
```

### Verification Steps

After copying, verify the resources:

1. **Check Directory Structure:**
   ```powershell
   # Verify key directories exist
   Test-Path "resources\connect\instances"
   Test-Path "resources\lexbots"
   Test-Path "resources\lambdas"
   ```

2. **Verify Mapping Files:**
   ```powershell
   # Check mapping files exist
   Test-Path "resources\flow_module_lex_bedrock_mappings.json"
   Test-Path "resources\arn_ssm_mappings.json"
   Test-Path "resources\lex_code_hook_mappings.json"
   ```

3. **Check Manifest Files:**
   ```powershell
   # Verify Connect instance manifests
   Get-ChildItem -Path "resources\connect\instances" -Recurse -Filter "manifest.json"
   ```

---

## Key Export Files Explained

### Mapping Files

#### `flow_module_lex_bedrock_mappings.json`
- **Location:** `resources/flow_module_lex_bedrock_mappings.json`
- **Purpose:** Comprehensive mapping of all flows, modules, Lex bots, Lambdas, and Bedrock KBs
- **Contains:**
  - All contact flows with their Lambda and Lex bot references
  - All contact flow modules with dependencies
  - Lex bot information including bot IDs and associated Lambdas/Bedrock KBs
  - Lambda function references
  - Bedrock Knowledge Base references

#### `arn_ssm_mappings.json`
- **Location:** `resources/arn_ssm_mappings.json`
- **Purpose:** Maps AWS resource ARNs to SSM parameter paths
- **Usage:** Used by CDK to resolve ARNs dynamically at deployment time
- **Format:**
  ```json
  {
    "arn_to_ssm_parameter": {
      "arn:aws:lex:...": "/connect/<env>/lex/<bot-name>/aliases/<alias>/arn",
      "arn:aws:lambda:...": "/connect/<env>/lambdas/<function-name>/arn"
    }
  }
  ```

#### `lex_code_hook_mappings.json`
- **Location:** `resources/lex_code_hook_mappings.json`
- **Purpose:** Maps Lex bots to Lambda functions used as code hooks
- **Usage:** Identifies which Lambdas are referenced by Lex bots

### CDK Contract Files

#### `manifest.json`
- **Location:** `resources/connect/instances/<instance-alias>/manifest.json`
- **Purpose:** Defines the CDK deployment contract
- **Key Fields:**
  - `deployOrder`: Order in which resources must be deployed
  - `source`: Source instance metadata
  - `target`: Target CDK references
  - `validation`: Validation rules

#### `inventory.json`
- **Location:** `resources/connect/instances/<instance-alias>/inventory.json`
- **Purpose:** Complete inventory of all exported resources
- **Contains:** Lists of flows, modules, queues, prompts, hours, Lex bots, and Lambdas

#### `_export_map.json`
- **Location:** `resources/connect/instances/<instance-alias>/_export_map.json`
- **Purpose:** Maps AWS resource IDs (UUIDs) to logical names
- **Usage:** Used during export to replace IDs with logical names

---

## Troubleshooting

### Export Failures

**Issue:** Export script fails with AWS credential errors
- **Solution:** Verify AWS profile is configured correctly
- **Check:** `aws configure list --profile <profile-name>`

**Issue:** Export fails on specific resource type
- **Solution:** Check AWS permissions for that resource type
- **Action:** Review IAM permissions for the export profile

**Issue:** Missing resources in export
- **Solution:** Check if resources exist in the target account
- **Action:** Verify account ID and region match

### Copy Process Issues

**Issue:** Files not copying correctly
- **Solution:** Check file permissions and disk space
- **Action:** Run PowerShell as administrator if needed

**Issue:** Mapping files missing
- **Solution:** Verify export completed successfully
- **Action:** Re-run export if mapping files are missing

---

## Best Practices

1. **Always Backup:** Backup the current `resources/` folder before copying new exports
2. **Verify Exports:** Check export logs for errors before copying
3. **Test CDK:** After copying, test CDK synthesis to verify resources
4. **Version Control:** Commit exported resources to version control
5. **Document Changes:** Document any manual changes made to exported resources

---

## Related Documentation

- `EXPORT_DOCUMENTATION.md` - Detailed export file formats and ARN mapping system
- `EXPORT_FILES_README.md` - Resource directory structure and file formats
- `EXPORT_QUICK_REFERENCE.md` - Quick reference guide for common tasks

