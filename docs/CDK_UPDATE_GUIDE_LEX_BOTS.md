# CDK Update Guide: Lex Bots

## Overview

This guide explains how to update CDK code when Lex bots are modified, including changes to Lambda functions referenced by Lex bots and Bedrock Knowledge Bases associated with Lex bots.

---

## When to Update CDK Code

Update CDK code when:
- A Lex bot is updated (intents, slots, locales changed)
- A Lambda function used as a code hook in a Lex bot is updated
- A Bedrock Knowledge Base associated with a Lex bot is updated
- A Lex bot is added or removed
- A Lex bot's alias configuration changes

---

## Understanding Lex Bot References

### Lex Bot ID

Each Lex bot has a unique **Bot ID** (e.g., `CVWBBRAP6T`) stored in:
- **Location:** `resources/lexbots/<bot-name>/expanded/Bot.json`
- **Field:** `identifier`

### Lex Bot References in Flows/Modules

Lex bots are referenced in Connect flows and modules using **alias ARNs**:
```
arn:aws:lex:<region>:<account>:bot-alias/<bot-id>/<alias-id>
```

Example:
```
arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev
```

### Mapping Files

Lex bot information is tracked in:
1. **`resources/flow_module_lex_bedrock_mappings.json`** - Maps bot IDs to bot names and dependencies
2. **`resources/arn_ssm_mappings.json`** - Maps Lex bot alias ARNs to SSM parameter paths
3. **`resources/lex_code_hook_mappings.json`** - Maps Lex bots to Lambda functions

---

## Step-by-Step Update Process

### Step 1: Re-export Resources

After updating a Lex bot in AWS, re-run the export:

```bash
python export_scripts/main.py --profile <profile> --region <region>
```

This will:
- Export the updated Lex bot definition
- Update mapping files with new bot information
- Update flow/module dependencies if bot references changed

### Step 2: Verify Bot Export

Check that the bot was exported correctly:

```powershell
# Check bot export exists
Test-Path "export_scripts\resources\lexbots\<bot-name>\expanded\Bot.json"

# Verify bot ID
$botJson = Get-Content "export_scripts\resources\lexbots\<bot-name>\expanded\Bot.json" | ConvertFrom-Json
Write-Host "Bot ID: $($botJson.identifier)"
```

### Step 3: Check Lambda Dependencies

If the Lex bot uses Lambda functions as code hooks, verify Lambda exports:

```powershell
# Check lex_code_hook_mappings.json
$hooks = Get-Content "export_scripts\output\lex_code_hook_mappings.json" | ConvertFrom-Json

# Find Lambda functions for your bot
$botId = "CVWBBRAP6T"  # Your bot ID
$botHooks = $hooks.bots.$botId
if ($botHooks) {
    Write-Host "Lambda ARNs used by bot:"
    $botHooks.code_hooks | ForEach-Object { Write-Host "  - $($_.lambda_arn)" }
}
```

### Step 4: Check Bedrock KB Dependencies

If the Lex bot uses Bedrock Knowledge Bases, verify KB exports:

```powershell
# Check flow_module_lex_bedrock_mappings.json
$mappings = Get-Content "export_scripts\output\flow_module_lex_bedrock_mappings.json" | ConvertFrom-Json

# Find Bedrock KBs for your bot
$botId = "CVWBBRAP6T"  # Your bot ID
$botInfo = $mappings.lex_bots.$botId
if ($botInfo.bedrock_knowledge_bases) {
    Write-Host "Bedrock KBs used by bot:"
    $botInfo.bedrock_knowledge_bases | ForEach-Object { Write-Host "  - $($_.id): $($_.arn)" }
}
```

### Step 5: Update CDK Stack Configuration

#### 5.1. Verify Lex Stack Discovery

The `LexBotsStack` automatically discovers bots from `resources/lexbots/`. Ensure your bot directory exists:

```powershell
# Verify bot directory exists
Test-Path "resources\lexbots\<bot-name>"
```

#### 5.2. Check Bot Whitelist (if applicable)

If your CDK configuration uses a bot whitelist, ensure your bot is included:

**Location:** `infra/config/project_profiles.py` or similar

```python
# Example bot whitelist configuration
lex_bot_whitelist = [
    "OFT-CCU-FAQ-Bot-ocfo-test",
    "Your-Bot-Name",
    # Add your bot name here if using whitelist
]
```

#### 5.3. Verify Lambda Stack Dependencies

If the Lex bot uses Lambda functions, ensure those Lambdas are deployed:

**Location:** `infra/stacks/deploy_stage.py`

The `LambdaStack` should discover Lambdas referenced by Lex bots automatically. Verify:

```python
# LambdaStack discovers lambdas from:
# 1. resources/lambdas/ directory
# 2. Flow references (via find_lambda_function_names_in_flows)
# 3. Lex bot code hooks (via lex_code_hook_mappings.json)

lambda_stack = LambdaStack(
    self,
    f"{stack_prefix}-lambda",
    # ... other parameters
    additional_function_names=list(all_lambda_names),  # Should include Lex bot Lambdas
)
```

**Action Required:**
- If Lambda is not auto-discovered, add it to `additional_function_names`
- Or ensure Lambda exists in `resources/lambdas/` directory

#### 5.4. Verify Bedrock KB Stack Dependencies

If the Lex bot uses Bedrock Knowledge Bases, ensure KBs are deployed:

**Location:** `infra/stacks/deploy_stage.py` or Bedrock KB stack

**Action Required:**
- Verify Bedrock KB exists in `resources/bedrock_kb/`
- Ensure KB stack creates SSM parameters for KB ARNs
- Verify SSM parameter path matches mapping in `arn_ssm_mappings.json`

### Step 6: Update ARN Mappings

The export process automatically updates `arn_ssm_mappings.json`. Verify the mappings:

```powershell
# Check ARN mappings
$arnMappings = Get-Content "export_scripts\output\arn_ssm_mappings.json" | ConvertFrom-Json

# Find mappings for your bot
$botAliasArn = "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev"
if ($arnMappings.arn_to_ssm_parameter.$botAliasArn) {
    Write-Host "SSM Path: $($arnMappings.arn_to_ssm_parameter.$botAliasArn)"
}
```

**Expected SSM Path Format:**
```
/connect/<environment>/lex/<bot-name>/aliases/<alias-id>/arn
```

Example:
```
/connect/oft-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/default/arn
```

### Step 7: Update Flow/Module Dependencies

If flows or modules reference the Lex bot, verify dependencies are updated:

**Location:** `resources/connect/instances/<instance>/flows/<flow-name>.json`

Check the `dependencies` section:

```json
{
  "dependencies": {
    "lexBots": [
      {
        "name": "OFT-CCU-FAQ-Bot-ocfo-test",
        "alias": "default"
      }
    ]
  }
}
```

**Action Required:**
- If bot name changed, update `dependencies.lexBots` in affected flows/modules
- Re-export flows/modules if they reference the updated bot

### Step 8: Copy Updated Resources

After verifying exports, copy to `resources/` folder:

```powershell
# Copy Lex bot
Copy-Item -Path "export_scripts\resources\lexbots\<bot-name>" -Destination "resources\lexbots\" -Recurse -Force

# Copy updated mapping files
Copy-Item -Path "export_scripts\output\flow_module_lex_bedrock_mappings.json" -Destination "resources\" -Force
Copy-Item -Path "export_scripts\output\arn_ssm_mappings.json" -Destination "resources\" -Force
Copy-Item -Path "export_scripts\output\lex_code_hook_mappings.json" -Destination "resources\" -Force
```

### Step 9: Verify CDK Synthesis

Test that CDK can synthesize correctly:

```bash
cdk synth
```

Check for:
- Lex bot stack includes your bot
- Lambda stack includes referenced Lambdas
- SSM parameter paths match mappings
- Flow/module dependencies resolve correctly

---

## Common Scenarios

### Scenario 1: Lex Bot Updated (No Lambda/KB Changes)

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated bot: `Copy-Item export_scripts\resources\lexbots\<bot-name> resources\lexbots\ -Recurse -Force`
3. Copy updated mapping files
4. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:** None (auto-discovery handles it)

### Scenario 2: Lex Bot Lambda Code Hook Updated

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated Lambda: `Copy-Item export_scripts\resources\lambdas\<lambda-name> resources\lambdas\ -Recurse -Force`
3. Copy updated Lex bot: `Copy-Item export_scripts\resources\lexbots\<bot-name> resources\lexbots\ -Recurse -Force`
4. Copy updated mapping files
5. Verify Lambda stack includes the Lambda
6. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Ensure Lambda exists in `resources/lambdas/`
- Verify Lambda stack auto-discovers it (or add to whitelist if used)

### Scenario 3: Lex Bot Bedrock KB Association Changed

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated Bedrock KB: `Copy-Item export_scripts\resources\bedrock_kb\<kb-name> resources\bedrock_kb\ -Recurse -Force`
3. Copy updated Lex bot: `Copy-Item export_scripts\resources\lexbots\<bot-name> resources\lexbots\ -Recurse -Force`
4. Copy updated mapping files
5. Verify Bedrock KB stack creates SSM parameters
6. Verify SSM parameter paths match `arn_ssm_mappings.json`
7. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Ensure Bedrock KB exists in `resources/bedrock_kb/`
- Verify Bedrock KB stack creates SSM parameters with correct paths
- Ensure SSM parameter path matches mapping in `arn_ssm_mappings.json`

### Scenario 4: New Lex Bot Added

**Steps:**
1. Export resources: `python export_scripts/main.py`
2. Copy new bot: `Copy-Item export_scripts\resources\lexbots\<new-bot-name> resources\lexbots\ -Recurse -Force`
3. Copy updated mapping files
4. If bot uses Lambdas, copy Lambda exports
5. If bot uses Bedrock KBs, copy KB exports
6. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- None if auto-discovery is enabled
- Add to bot whitelist if using whitelist approach

### Scenario 5: Lex Bot Removed

**Steps:**
1. Remove bot directory: `Remove-Item resources\lexbots\<bot-name> -Recurse -Force`
2. Re-export to update mappings: `python export_scripts/main.py`
3. Copy updated mapping files
4. Remove bot references from flows/modules (if any)
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Remove bot from whitelist if using whitelist approach
- Update flows/modules that reference the bot

---

## CDK Stack Locations

### Lex Bots Stack
**File:** `infra/stacks/lex_stack.py`
**Class:** `LexBotsStack`

**Key Methods:**
- Auto-discovers bots from `resources/lexbots/`
- Creates SSM parameters for bot alias ARNs
- Integrates bots with Connect instance

### Lambda Stack
**File:** `infra/stacks/lambda_stack.py`
**Class:** `LambdaStack`

**Key Methods:**
- Discovers Lambdas from `resources/lambdas/`
- Discovers Lambdas referenced in flows
- Creates SSM parameters for Lambda ARNs

### Deploy Stage
**File:** `infra/stacks/deploy_stage.py`
**Class:** `DeployStage`

**Key Methods:**
- Orchestrates stack dependencies
- Passes Lambda ARNs to Lex stack
- Passes Lex ARNs to Flow stack

---

## Verification Checklist

After updating Lex bot resources, verify:

- [ ] Bot export exists in `resources/lexbots/<bot-name>/`
- [ ] Bot ID matches in `Bot.json` (`identifier` field)
- [ ] Mapping files updated (`flow_module_lex_bedrock_mappings.json`, `arn_ssm_mappings.json`)
- [ ] Lambda dependencies exported (if applicable)
- [ ] Bedrock KB dependencies exported (if applicable)
- [ ] Flow/module dependencies updated (if flows reference bot)
- [ ] CDK synthesis succeeds: `cdk synth`
- [ ] Lex stack includes bot
- [ ] Lambda stack includes referenced Lambdas (if applicable)
- [ ] SSM parameter paths match mappings

---

## Troubleshooting

### Issue: Bot Not Deploying

**Symptoms:** CDK synthesis succeeds but bot not created

**Solutions:**
1. Verify bot directory exists in `resources/lexbots/`
2. Check bot whitelist (if using whitelist approach)
3. Verify bot export ZIP file exists
4. Check CDK logs for specific errors

### Issue: Lambda Not Found

**Symptoms:** Lex bot references Lambda but Lambda not deployed

**Solutions:**
1. Verify Lambda exists in `resources/lambdas/`
2. Check `lex_code_hook_mappings.json` for Lambda reference
3. Verify Lambda stack includes the Lambda
4. Check Lambda whitelist (if using whitelist approach)

### Issue: SSM Parameter Mismatch

**Symptoms:** Flow references Lex bot but SSM parameter not found

**Solutions:**
1. Verify `arn_ssm_mappings.json` contains bot alias ARN
2. Check SSM parameter path matches mapping
3. Verify Lex stack creates SSM parameter
4. Check parameter name format matches expected pattern

---

## Related Documentation

- `EXPORT_PROCESS_DOCUMENTATION.md` - Export process overview
- `CDK_UPDATE_GUIDE_LAMBDAS.md` - Lambda update guide
- `CDK_UPDATE_GUIDE_FLOWS.md` - Flow update guide
- `resources/README.md` - Resources directory structure

