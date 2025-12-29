# CDK Update Guide: Lambda Functions

## Overview

This guide explains how to update CDK code when Lambda functions are modified, including changes to Lambda code, configuration, dependencies, or when Lambdas are added or removed.

---

## When to Update CDK Code

Update CDK code when:
- Lambda function code is updated
- Lambda function configuration changes (runtime, timeout, memory, environment variables)
- Lambda function dependencies change (requirements.txt)
- Lambda function IAM role changes
- Lambda function VPC configuration changes
- A new Lambda function is added
- A Lambda function is removed
- Lambda function is referenced by new flows/modules/Lex bots

---

## Understanding Lambda References

### Lambda Function Names

Lambda functions are identified by their **function name** (e.g., `dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0f-381e1e`).

### Lambda References in Flows/Modules

Lambdas are referenced in Connect flows and modules using **Lambda ARNs**:
```
arn:aws:lambda:<region>:<account>:function:<function-name>
```

Example:
```
arn:aws:lambda:us-east-1:647132523552:function:dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0f-381e1e
```

### Lambda References in Lex Bots

Lambdas used as Lex bot code hooks are referenced via **Lambda ARNs** in the bot configuration.

### Mapping Files

Lambda information is tracked in:
1. **`resources/flow_module_lex_bedrock_mappings.json`** - Maps Lambda ARNs to function names
2. **`resources/arn_ssm_mappings.json`** - Maps Lambda ARNs to SSM parameter paths
3. **`resources/lex_code_hook_mappings.json`** - Maps Lex bots to Lambda functions

---

## Step-by-Step Update Process

### Step 1: Re-export Resources

After updating a Lambda function in AWS, re-run the export:

```bash
python export_scripts/main.py --profile <profile> --region <region>
```

This will:
- Export the updated Lambda function code and configuration
- Update mapping files with new Lambda information
- Update flow/module dependencies if Lambda references changed
- Generate updated `requirements.txt` if Python Lambda

### Step 2: Verify Lambda Export

Check that the Lambda was exported correctly:

```powershell
# Check Lambda export exists
Test-Path "export_scripts\resources\lambdas\<function-name>\function.json"

# Verify Lambda configuration
$lambdaConfig = Get-Content "export_scripts\resources\lambdas\<function-name>\function.json" | ConvertFrom-Json
Write-Host "Function Name: $($lambdaConfig.FunctionName)"
Write-Host "Runtime: $($lambdaConfig.Runtime)"
Write-Host "Handler: $($lambdaConfig.Handler)"
Write-Host "Timeout: $($lambdaConfig.Timeout)"
Write-Host "Memory: $($lambdaConfig.MemorySize)"
```

### Step 3: Verify Lambda Code

Check that Lambda source code was exported:

```powershell
# Check source code directory
Test-Path "export_scripts\resources\lambdas\<function-name>\src"

# List source files
Get-ChildItem "export_scripts\resources\lambdas\<function-name>\src" -Recurse
```

### Step 4: Verify Requirements.txt (Python Lambdas)

For Python Lambdas, verify `requirements.txt` was generated:

```powershell
# Check requirements.txt exists
Test-Path "export_scripts\resources\lambdas\<function-name>\requirements.txt"

# View dependencies
Get-Content "export_scripts\resources\lambdas\<function-name>\requirements.txt"
```

**Note:** If `requirements.txt` is missing or incomplete, you may need to manually update it based on Lambda code imports.

### Step 5: Check Lambda Dependencies

Verify where the Lambda is referenced:

#### 5.1. Check Flow/Module References

```powershell
# Check flow_module_lex_bedrock_mappings.json
$mappings = Get-Content "export_scripts\output\flow_module_lex_bedrock_mappings.json" | ConvertFrom-Json

# Find flows/modules using this Lambda
$lambdaArn = "arn:aws:lambda:us-east-1:647132523552:function:<function-name>"

# Search in environments
foreach ($envName in $mappings.environments.PSObject.Properties.Name) {
    $env = $mappings.environments.$envName
    
    # Check flows
    foreach ($flow in $env.contact_flows) {
        if ($flow.lambda_arns -contains $lambdaArn) {
            Write-Host "Flow '$($flow.flow_name)' uses Lambda"
        }
    }
    
    # Check modules
    foreach ($module in $env.contact_flow_modules) {
        if ($module.lambda_arns -contains $lambdaArn) {
            Write-Host "Module '$($module.module_name)' uses Lambda"
        }
    }
}
```

#### 5.2. Check Lex Bot References

```powershell
# Check lex_code_hook_mappings.json
$hooks = Get-Content "export_scripts\output\lex_code_hook_mappings.json" | ConvertFrom-Json

# Find Lex bots using this Lambda
$lambdaArn = "arn:aws:lambda:us-east-1:647132523552:function:<function-name>"

foreach ($botId in $hooks.bots.PSObject.Properties.Name) {
    $bot = $hooks.bots.$botId
    foreach ($hook in $bot.code_hooks) {
        if ($hook.lambda_arn -eq $lambdaArn) {
            Write-Host "Lex bot '$($bot.bot_name)' uses Lambda as code hook"
        }
    }
}
```

### Step 6: Update CDK Stack Configuration

#### 6.1. Verify Lambda Stack Discovery

The `LambdaStack` automatically discovers Lambdas from `resources/lambdas/`. Ensure your Lambda directory exists:

```powershell
# Verify Lambda directory exists
Test-Path "resources\lambdas\<function-name>"
```

#### 6.2. Check Lambda Whitelist (if applicable)

If your CDK configuration uses a Lambda whitelist, ensure your Lambda is included:

**Location:** `infra/config/project_profiles.py` or similar

```python
# Example Lambda whitelist configuration
lambda_whitelist = [
    "dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0f-381e1e",
    "your-lambda-function-name",
    # Add your Lambda name here if using whitelist
]
```

#### 6.3. Verify Lambda Discovery in Deploy Stage

**Location:** `infra/stacks/deploy_stage.py`

The `LambdaStack` discovers Lambdas from multiple sources:

```python
# Discover Lambdas from resources/lambdas directory
discovered_lambdas = discover_lambdas()

# Also discover Lambdas referenced in flows
flows_base_dir = os.path.join(repo_root, "resources", "connect", "instances", instance_folder, "flows")
if os.path.isdir(flows_base_dir):
    flow_lambda_names, _ = find_lambda_function_names_in_flows(flows_base_dir, project=project, environment=environment_name)

# Combine discovered and flow-referenced Lambdas
all_lambda_names = set(discovered_lambda_names) | set(flow_lambda_names)

lambda_stack = LambdaStack(
    self,
    f"{stack_prefix}-lambda",
    # ... other parameters
    additional_function_names=list(all_lambda_names),  # Should include your Lambda
)
```

**Action Required:**
- If Lambda is not auto-discovered, add it to `additional_function_names`
- Or ensure Lambda exists in `resources/lambdas/` directory
- If Lambda is only referenced by Lex bots, ensure it's discovered via `lex_code_hook_mappings.json`

#### 6.4. Verify IAM Role Export

If Lambda uses a custom IAM role, verify the role is exported:

```powershell
# Check IAM role export
$lambdaConfig = Get-Content "export_scripts\resources\lambdas\<function-name>\function.json" | ConvertFrom-Json
$roleArn = $lambdaConfig.Role
$roleName = ($roleArn -split '/')[-1]

# Check if role is exported
Test-Path "export_scripts\resources\iam\roles\$roleName.json"
```

**Action Required:**
- If IAM role is missing, ensure `iam_role_exporter.py` exports it
- Verify role exists in `resources/iam/roles/` after export

#### 6.5. Verify VPC Configuration (if applicable)

If Lambda uses VPC configuration, verify VPC config export:

```powershell
# Check VPC configuration
$lambdaConfig = Get-Content "export_scripts\resources\lambdas\<function-name>\function.json" | ConvertFrom-Json
if ($lambdaConfig.VpcConfig) {
    Write-Host "VPC Config:"
    Write-Host "  Subnets: $($lambdaConfig.VpcConfig.SubnetIds -join ', ')"
    Write-Host "  Security Groups: $($lambdaConfig.VpcConfig.SecurityGroupIds -join ', ')"
}
```

**Action Required:**
- Verify VPC configs are exported to `resources/vpc_configs/`
- Ensure VPC IDs match your CDK stack configuration

### Step 7: Update ARN Mappings

The export process automatically updates `arn_ssm_mappings.json`. Verify the mappings:

```powershell
# Check ARN mappings
$arnMappings = Get-Content "export_scripts\output\arn_ssm_mappings.json" | ConvertFrom-Json

# Find mappings for your Lambda
$lambdaArn = "arn:aws:lambda:us-east-1:647132523552:function:<function-name>"
if ($arnMappings.arn_to_ssm_parameter.$lambdaArn) {
    Write-Host "SSM Path: $($arnMappings.arn_to_ssm_parameter.$lambdaArn)"
}
```

**Expected SSM Path Format:**
```
/connect/<environment>/lambdas/<function-name>/arn
```

Example:
```
/connect/oft-aws-test/lambdas/dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0f-381e1e/arn
```

### Step 8: Update Flow/Module Dependencies

If flows or modules reference the Lambda, verify dependencies are updated:

**Location:** `resources/connect/instances/<instance>/flows/<flow-name>.json`

Check the `dependencies` section:

```json
{
  "dependencies": {
    "lambdas": [
      "dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0f-381e1e"
    ]
  }
}
```

**Action Required:**
- If Lambda name changed, update `dependencies.lambdas` in affected flows/modules
- Re-export flows/modules if they reference the updated Lambda

### Step 9: Copy Updated Resources

After verifying exports, copy to `resources/` folder:

```powershell
# Copy Lambda function
Copy-Item -Path "export_scripts\resources\lambdas\<function-name>" -Destination "resources\lambdas\" -Recurse -Force

# Copy updated mapping files
Copy-Item -Path "export_scripts\output\flow_module_lex_bedrock_mappings.json" -Destination "resources\" -Force
Copy-Item -Path "export_scripts\output\arn_ssm_mappings.json" -Destination "resources\" -Force
Copy-Item -Path "export_scripts\output\lex_code_hook_mappings.json" -Destination "resources\" -Force

# Copy IAM role if updated
if (Test-Path "export_scripts\resources\iam\roles\<role-name>.json") {
    Copy-Item -Path "export_scripts\resources\iam\roles\<role-name>.json" -Destination "resources\iam\roles\" -Force
}
```

### Step 10: Verify CDK Synthesis

Test that CDK can synthesize correctly:

```bash
cdk synth
```

Check for:
- Lambda stack includes your Lambda
- Lambda code and configuration are correct
- Requirements.txt is valid (for Python Lambdas)
- IAM role is referenced correctly
- VPC configuration is correct (if applicable)
- SSM parameter paths match mappings
- Flow/module dependencies resolve correctly

---

## Common Scenarios

### Scenario 1: Lambda Code Updated

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated Lambda: `Copy-Item export_scripts\resources\lambdas\<function-name> resources\lambdas\ -Recurse -Force`
3. Copy updated mapping files
4. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:** None (auto-discovery handles it)

### Scenario 2: Lambda Configuration Updated (Runtime, Timeout, Memory)

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated Lambda: `Copy-Item export_scripts\resources\lambdas\<function-name> resources\lambdas\ -Recurse -Force`
3. Verify `function.json` has updated configuration
4. Copy updated mapping files
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- None if CDK reads from `function.json`
- Manual update if CDK has hardcoded values

### Scenario 3: Lambda Dependencies Updated (requirements.txt)

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Verify `requirements.txt` is updated
3. Copy updated Lambda: `Copy-Item export_scripts\resources\lambdas\<function-name> resources\lambdas\ -Recurse -Force`
4. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- None if CDK reads from `requirements.txt`
- Manual update if CDK has hardcoded dependencies

### Scenario 4: Lambda IAM Role Updated

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated Lambda: `Copy-Item export_scripts\resources\lambdas\<function-name> resources\lambdas\ -Recurse -Force`
3. Copy updated IAM role: `Copy-Item export_scripts\resources\iam\roles\<role-name>.json resources\iam\roles\ -Force`
4. Verify IAM role stack includes the role
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Ensure IAM role exists in `resources/iam/roles/`
- Verify IAM role stack creates the role

### Scenario 5: Lambda VPC Configuration Updated

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated Lambda: `Copy-Item export_scripts\resources\lambdas\<function-name> resources\lambdas\ -Recurse -Force`
3. Copy updated VPC configs: `Copy-Item export_scripts\resources\vpc_configs\* resources\vpc_configs\ -Recurse -Force`
4. Verify VPC IDs match CDK stack configuration
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify VPC IDs in CDK stack match exported VPC configs
- Update VPC configuration if VPC IDs changed

### Scenario 6: New Lambda Added

**Steps:**
1. Export resources: `python export_scripts/main.py`
2. Copy new Lambda: `Copy-Item export_scripts\resources\lambdas\<new-function-name> resources\lambdas\ -Recurse -Force`
3. Copy updated mapping files
4. Copy IAM role if new: `Copy-Item export_scripts\resources\iam\roles\<role-name>.json resources\iam\roles\ -Force`
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- None if auto-discovery is enabled
- Add to Lambda whitelist if using whitelist approach

### Scenario 7: Lambda Removed

**Steps:**
1. Remove Lambda directory: `Remove-Item resources\lambdas\<function-name> -Recurse -Force`
2. Re-export to update mappings: `python export_scripts/main.py`
3. Copy updated mapping files
4. Remove Lambda references from flows/modules (if any)
5. Remove Lambda references from Lex bots (if any)
6. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Remove Lambda from whitelist if using whitelist approach
- Update flows/modules that reference the Lambda

---

## CDK Stack Locations

### Lambda Stack
**File:** `infra/stacks/lambda_stack.py`
**Class:** `LambdaStack`

**Key Methods:**
- Discovers Lambdas from `resources/lambdas/`
- Discovers Lambdas referenced in flows
- Creates SSM parameters for Lambda ARNs
- Deploys Lambda functions with code and configuration

### Deploy Stage
**File:** `infra/stacks/deploy_stage.py`
**Class:** `DeployStage`

**Key Methods:**
- Orchestrates stack dependencies
- Discovers Lambdas from multiple sources
- Passes Lambda ARNs to other stacks (Lex, Flows)

---

## Verification Checklist

After updating Lambda resources, verify:

- [ ] Lambda export exists in `resources/lambdas/<function-name>/`
- [ ] Lambda configuration (`function.json`) is correct
- [ ] Lambda source code (`src/`) is exported
- [ ] Requirements.txt is generated and correct (Python Lambdas)
- [ ] IAM role is exported (if custom role)
- [ ] VPC configuration is exported (if applicable)
- [ ] Mapping files updated (`flow_module_lex_bedrock_mappings.json`, `arn_ssm_mappings.json`)
- [ ] Flow/module dependencies updated (if flows reference Lambda)
- [ ] Lex bot dependencies updated (if Lex bots reference Lambda)
- [ ] CDK synthesis succeeds: `cdk synth`
- [ ] Lambda stack includes Lambda
- [ ] SSM parameter paths match mappings

---

## Troubleshooting

### Issue: Lambda Not Deploying

**Symptoms:** CDK synthesis succeeds but Lambda not created

**Solutions:**
1. Verify Lambda directory exists in `resources/lambdas/`
2. Check Lambda whitelist (if using whitelist approach)
3. Verify Lambda function.json is valid JSON
4. Check CDK logs for specific errors

### Issue: Lambda Code Not Updating

**Symptoms:** Lambda deploys but code doesn't change

**Solutions:**
1. Verify source code directory exists and has files
2. Check CDK Lambda construct is reading from correct path
3. Verify requirements.txt is updated (Python Lambdas)
4. Force CDK to rebuild: `cdk deploy --force`

### Issue: Lambda Dependencies Missing

**Symptoms:** Lambda fails at runtime with import errors

**Solutions:**
1. Verify `requirements.txt` includes all dependencies
2. Check Lambda code imports match requirements.txt
3. Verify CDK installs dependencies during deployment
4. Check Lambda runtime matches requirements

### Issue: SSM Parameter Mismatch

**Symptoms:** Flow references Lambda but SSM parameter not found

**Solutions:**
1. Verify `arn_ssm_mappings.json` contains Lambda ARN
2. Check SSM parameter path matches mapping
3. Verify Lambda stack creates SSM parameter
4. Check parameter name format matches expected pattern

---

## Related Documentation

- `EXPORT_PROCESS_DOCUMENTATION.md` - Export process overview
- `CDK_UPDATE_GUIDE_LEX_BOTS.md` - Lex bot update guide
- `CDK_UPDATE_GUIDE_FLOWS.md` - Flow update guide
- `resources/README.md` - Resources directory structure

