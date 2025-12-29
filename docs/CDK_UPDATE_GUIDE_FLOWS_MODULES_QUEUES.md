# CDK Update Guide: Flows, Modules, Queues, Routing Profiles, and Hours of Operation

## Overview

This guide explains how to update CDK code when Connect resources (flows, modules, queues, routing profiles, hours of operation) are modified, added, or removed. This includes maintaining dependencies on modules, queues, Lambdas, Lex bots, other flows, prompts, and hours of operation.

---

## When to Update CDK Code

Update CDK code when:
- A contact flow is updated or added
- A contact flow module is updated or added
- A queue is updated or added
- A routing profile is updated or added
- Hours of operation are updated or added
- Dependencies between resources change (flows reference modules/queues/Lex bots/Lambdas)
- Resource references change (queue references hours, routing profile references queues)

---

## Understanding Resource Dependencies

### Dependency Hierarchy

Resources have a specific dependency order (defined in `manifest.json`):

1. **Hours of Operation** - No dependencies
2. **Prompts** - No dependencies
3. **Queues** - May reference hours of operation and prompts
4. **Routing Profiles** - Depend on queues
5. **Contact Flow Modules** - May reference queues, prompts, hours, Lambdas, Lex bots
6. **Contact Flows** - Depend on modules, queues, prompts, hours, Lambdas, Lex bots, other flows

### Dependency Tracking

Dependencies are tracked in resource JSON files:

**Location:** `resources/connect/instances/<instance>/flows/<flow-name>.json`

```json
{
  "dependencies": {
    "queues": ["CustomerServiceQueue"],
    "prompts": ["WelcomePrompt"],
    "hours": ["BusinessHours"],
    "modules": ["BroadcastModule"],
    "flows": ["OtherFlow"],
    "lambdas": ["my-lambda-function"],
    "lexBots": [
      {
        "name": "OFT-CCU-FAQ-Bot-ocfo-test",
        "alias": "default"
      }
    ]
  }
}
```

---

## Step-by-Step Update Process

### Step 1: Re-export Resources

After updating Connect resources in AWS, re-run the export:

```bash
python export_scripts/main.py --profile <profile> --region <region>
```

This will:
- Export updated flows, modules, queues, routing profiles, hours
- Update dependency tracking
- Update mapping files with new resource information
- Generate updated `manifest.json` with deployment order

### Step 2: Verify Resource Exports

Check that resources were exported correctly:

#### 2.1. Verify Flow Export

```powershell
# Check flow export exists
Test-Path "export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json"

# Verify flow configuration
$flowConfig = Get-Content "export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json" | ConvertFrom-Json
Write-Host "Flow Name: $($flowConfig.logicalName)"
Write-Host "Dependencies: $($flowConfig.dependencies | ConvertTo-Json)"
```

#### 2.2. Verify Module Export

```powershell
# Check module export exists
Test-Path "export_scripts\resources\connect\instances\<instance>\contact_flow_modules\<module-name>.json"

# Verify module configuration
$moduleConfig = Get-Content "export_scripts\resources\connect\instances\<instance>\contact_flow_modules\<module-name>.json" | ConvertFrom-Json
Write-Host "Module Name: $($moduleConfig.logicalName)"
Write-Host "Dependencies: $($moduleConfig.dependencies | ConvertTo-Json)"
```

#### 2.3. Verify Queue Export

```powershell
# Check queue export exists
Test-Path "export_scripts\resources\connect\instances\<instance>\queues\<queue-name>.json"

# Verify queue configuration
$queueConfig = Get-Content "export_scripts\resources\connect\instances\<instance>\queues\<queue-name>.json" | ConvertFrom-Json
Write-Host "Queue Name: $($queueConfig.Name)"
Write-Host "Hours of Operation: $($queueConfig.HoursOfOperationId)"
```

#### 2.4. Verify Routing Profile Export

```powershell
# Check routing profile export exists
Test-Path "export_scripts\resources\connect\instances\<instance>\routing_profiles\<profile-name>.json"

# Verify routing profile configuration
$profileConfig = Get-Content "export_scripts\resources\connect\instances\<instance>\routing_profiles\<profile-name>.json" | ConvertFrom-Json
Write-Host "Profile Name: $($profileConfig.Name)"
Write-Host "Default Queue: $($profileConfig.DefaultOutboundQueueId)"
```

#### 2.5. Verify Hours of Operation Export

```powershell
# Check hours export exists
Test-Path "export_scripts\resources\connect\instances\<instance>\hours_of_operation\<hours-name>.json"

# Verify hours configuration
$hoursConfig = Get-Content "export_scripts\resources\connect\instances\<instance>\hours_of_operation\<hours-name>.json" | ConvertFrom-Json
Write-Host "Hours Name: $($hoursConfig.Name)"
```

### Step 3: Verify Dependencies

#### 3.1. Check Flow Dependencies

```powershell
# Check flow dependencies
$flowConfig = Get-Content "export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json" | ConvertFrom-Json
$deps = $flowConfig.dependencies

Write-Host "Queues: $($deps.queues -join ', ')"
Write-Host "Prompts: $($deps.prompts -join ', ')"
Write-Host "Hours: $($deps.hours -join ', ')"
Write-Host "Modules: $($deps.modules -join ', ')"
Write-Host "Flows: $($deps.flows -join ', ')"
Write-Host "Lambdas: $($deps.lambdas -join ', ')"
Write-Host "Lex Bots: $($deps.lexBots | ConvertTo-Json)"
```

#### 3.2. Verify Referenced Resources Exist

```powershell
# Verify queues exist
foreach ($queue in $deps.queues) {
    $queuePath = "export_scripts\resources\connect\instances\<instance>\queues\$queue.json"
    if (-not (Test-Path $queuePath)) {
        Write-Host "WARNING: Queue '$queue' not found" -ForegroundColor Yellow
    }
}

# Verify modules exist
foreach ($module in $deps.modules) {
    $modulePath = "export_scripts\resources\connect\instances\<instance>\contact_flow_modules\$module.json"
    if (-not (Test-Path $modulePath)) {
        Write-Host "WARNING: Module '$module' not found" -ForegroundColor Yellow
    }
}

# Verify Lambdas exist
foreach ($lambda in $deps.lambdas) {
    $lambdaPath = "export_scripts\resources\lambdas\$lambda"
    if (-not (Test-Path $lambdaPath)) {
        Write-Host "WARNING: Lambda '$lambda' not found" -ForegroundColor Yellow
    }
}
```

### Step 4: Verify Manifest.json

Check that `manifest.json` has correct deployment order:

```powershell
# Check manifest.json
$manifest = Get-Content "export_scripts\resources\connect\instances\<instance>\manifest.json" | ConvertFrom-Json

Write-Host "Deployment Order:"
$manifest.deployOrder | ForEach-Object { Write-Host "  - $_" }
```

**Expected Order:**
1. `hours`
2. `prompts`
3. `queues`
4. `routing_profiles`
5. `modules`
6. `flows`

### Step 5: Update CDK Stack Configuration

#### 5.1. Verify Hours Stack

**Location:** `infra/stacks/hours_stack.py`

Hours stack should discover hours from exports:

```powershell
# Verify hours exports exist
Get-ChildItem "export_scripts\resources\connect\instances\<instance>\hours_of_operation\*.json"
```

**Action Required:**
- Verify hours stack reads from correct directory
- Ensure hours stack creates SSM parameters for hours ARNs

#### 5.2. Verify Queues Stack

**Location:** `infra/stacks/queues_stack.py`

Queues stack should discover queues and reference hours:

```powershell
# Verify queue exports exist
Get-ChildItem "export_scripts\resources\connect\instances\<instance>\queues\*.json"
```

**Action Required:**
- Verify queues stack reads from correct directory
- Ensure queues stack references hours ARNs from hours stack
- Verify queues stack creates SSM parameters for queue ARNs

#### 5.3. Verify Routing Profiles Stack

**Location:** `infra/stacks/routing_profiles_stack.py`

Routing profiles stack should discover profiles and reference queues:

```powershell
# Verify routing profile exports exist
Get-ChildItem "export_scripts\resources\connect\instances\<instance>\routing_profiles\*.json"
```

**Action Required:**
- Verify routing profiles stack reads from correct directory
- Ensure routing profiles stack references queue ARNs from queues stack
- Verify queue references in routing profiles match exported queue names

#### 5.4. Verify Modules Stack

**Location:** `infra/stacks/modules_stack.py`

Modules stack should discover modules and reference dependencies:

```powershell
# Verify module exports exist
Get-ChildItem "export_scripts\resources\connect\instances\<instance>\contact_flow_modules\*.json"
```

**Action Required:**
- Verify modules stack reads from correct directory
- Ensure modules stack references:
  - Queue ARNs from queues stack
  - Lambda ARNs from lambda stack
  - Lex bot ARNs from lex stack
- Verify modules stack creates SSM parameters for module ARNs

#### 5.5. Verify Flows Stack

**Location:** `infra/stacks/connect_flows_stack.py`

Flows stack should discover flows and reference all dependencies:

```powershell
# Verify flow exports exist
Get-ChildItem "export_scripts\resources\connect\instances\<instance>\flows\*.json"
```

**Action Required:**
- Verify flows stack reads from correct directory
- Ensure flows stack references:
  - Module ARNs from modules stack
  - Queue ARNs from queues stack
  - Lambda ARNs from lambda stack
  - Lex bot ARNs from lex stack
  - Hours ARNs from hours stack
  - Other flow ARNs (for flow-to-flow transfers)

#### 5.6. Verify Stack Dependencies in Deploy Stage

**Location:** `infra/stacks/deploy_stage.py`

Verify stack dependencies are correct:

```python
# Stack dependency order should match manifest.json deployOrder:
# 1. Hours Stack
# 2. Prompts Stack (External Refs)
# 3. Queues Stack (depends on Hours)
# 4. Routing Profiles Stack (depends on Queues)
# 5. Modules Stack (depends on Queues, Lambdas, Lex)
# 6. Flows Stack (depends on all above)
```

**Action Required:**
- Verify `add_dependency()` calls match dependency hierarchy
- Ensure ARNs are passed between stacks correctly

### Step 6: Update ARN Mappings

The export process automatically updates `arn_ssm_mappings.json`. Verify the mappings:

```powershell
# Check ARN mappings
$arnMappings = Get-Content "export_scripts\output\arn_ssm_mappings.json" | ConvertFrom-Json

# Find mappings for your resource
$resourceArn = "arn:aws:connect:...:contact-flow/..."
if ($arnMappings.arn_to_ssm_parameter.$resourceArn) {
    Write-Host "SSM Path: $($arnMappings.arn_to_ssm_parameter.$resourceArn)"
}
```

**Expected SSM Path Formats:**
- Flow: `/connect/<env>/contact_flows/<flow-name>/arn`
- Module: `/connect/<env>/contact_flow_modules/<module-name>/arn`
- Queue: `/connect/<env>/queues/<queue-name>/arn`
- Hours: `/connect/<env>/hours_of_operation/<hours-name>/arn`

### Step 7: Copy Updated Resources

After verifying exports, copy to `resources/` folder:

```powershell
# Copy Connect resources
Copy-Item -Path "export_scripts\resources\connect\instances\<instance>" -Destination "resources\connect\instances\" -Recurse -Force

# Copy updated mapping files
Copy-Item -Path "export_scripts\output\flow_module_lex_bedrock_mappings.json" -Destination "resources\" -Force
Copy-Item -Path "export_scripts\output\arn_ssm_mappings.json" -Destination "resources\" -Force
```

### Step 8: Verify CDK Synthesis

Test that CDK can synthesize correctly:

```bash
cdk synth
```

Check for:
- All stacks synthesize successfully
- Resource dependencies resolve correctly
- SSM parameter paths match mappings
- Stack dependencies are correct

---

## Common Scenarios

### Scenario 1: Flow Updated (Dependencies Unchanged)

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated flow: `Copy-Item export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json resources\connect\instances\<instance>\flows\ -Force`
3. Copy updated mapping files
4. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:** None (auto-discovery handles it)

### Scenario 2: Flow Updated with New Module Dependency

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Verify module exists: `Test-Path resources\connect\instances\<instance>\contact_flow_modules\<module-name>.json`
3. Copy updated flow: `Copy-Item export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json resources\connect\instances\<instance>\flows\ -Force`
4. Copy updated module if changed: `Copy-Item export_scripts\resources\connect\instances\<instance>\contact_flow_modules\<module-name>.json resources\connect\instances\<instance>\contact_flow_modules\ -Force`
5. Copy updated mapping files
6. Verify flow dependencies include module
7. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify modules stack includes the module
- Verify flows stack references module ARN correctly

### Scenario 3: Flow Updated with New Lambda Dependency

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Verify Lambda exists: `Test-Path resources\lambdas\<lambda-name>`
3. Copy updated flow: `Copy-Item export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json resources\connect\instances\<instance>\flows\ -Force`
4. Copy updated Lambda if changed: `Copy-Item export_scripts\resources\lambdas\<lambda-name> resources\lambdas\ -Recurse -Force`
5. Copy updated mapping files
6. Verify flow dependencies include Lambda
7. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify lambda stack includes the Lambda
- Verify flows stack references Lambda ARN correctly

### Scenario 4: Flow Updated with New Lex Bot Dependency

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Verify Lex bot exists: `Test-Path resources\lexbots\<bot-name>`
3. Copy updated flow: `Copy-Item export_scripts\resources\connect\instances\<instance>\flows\<flow-name>.json resources\connect\instances\<instance>\flows\ -Force`
4. Copy updated Lex bot if changed: `Copy-Item export_scripts\resources\lexbots\<bot-name> resources\lexbots\ -Recurse -Force`
5. Copy updated mapping files
6. Verify flow dependencies include Lex bot
7. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify lex stack includes the bot
- Verify flows stack references Lex bot ARN correctly

### Scenario 5: Queue Updated with New Hours Dependency

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Verify hours exist: `Test-Path resources\connect\instances\<instance>\hours_of_operation\<hours-name>.json`
3. Copy updated queue: `Copy-Item export_scripts\resources\connect\instances\<instance>\queues\<queue-name>.json resources\connect\instances\<instance>\queues\ -Force`
4. Copy updated hours if changed: `Copy-Item export_scripts\resources\connect\instances\<instance>\hours_of_operation\<hours-name>.json resources\connect\instances\<instance>\hours_of_operation\ -Force`
5. Copy updated mapping files
6. Verify queue references hours correctly
7. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify hours stack includes the hours
- Verify queues stack references hours ARN correctly

### Scenario 6: Routing Profile Updated with New Queue Dependency

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Verify queue exists: `Test-Path resources\connect\instances\<instance>\queues\<queue-name>.json`
3. Copy updated routing profile: `Copy-Item export_scripts\resources\connect\instances\<instance>\routing_profiles\<profile-name>.json resources\connect\instances\<instance>\routing_profiles\ -Force`
4. Copy updated queue if changed: `Copy-Item export_scripts\resources\connect\instances\<instance>\queues\<queue-name>.json resources\connect\instances\<instance>\queues\ -Force`
5. Copy updated mapping files
6. Verify routing profile references queue correctly
7. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify queues stack includes the queue
- Verify routing profiles stack references queue ARN correctly

### Scenario 7: New Flow Added

**Steps:**
1. Export resources: `python export_scripts/main.py`
2. Copy new flow: `Copy-Item export_scripts\resources\connect\instances\<instance>\flows\<new-flow-name>.json resources\connect\instances\<instance>\flows\ -Force`
3. Copy all dependencies (modules, queues, Lambdas, Lex bots, etc.)
4. Copy updated mapping files
5. Verify flow dependencies are correct
6. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- None if auto-discovery is enabled
- Add to flow whitelist if using whitelist approach

### Scenario 8: Flow Removed

**Steps:**
1. Remove flow: `Remove-Item resources\connect\instances\<instance>\flows\<flow-name>.json -Force`
2. Re-export to update mappings: `python export_scripts/main.py`
3. Copy updated mapping files
4. Remove flow references from other flows (if any)
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Remove flow from whitelist if using whitelist approach
- Update other flows that reference the removed flow

---

## CDK Stack Locations

### Hours Stack
**File:** `infra/stacks/hours_stack.py`
**Class:** `HoursStack`

**Key Methods:**
- Discovers hours from exports
- Creates SSM parameters for hours ARNs

### Queues Stack
**File:** `infra/stacks/queues_stack.py`
**Class:** `QueuesStack`

**Key Methods:**
- Discovers queues from exports
- References hours ARNs from hours stack
- Creates SSM parameters for queue ARNs

### Routing Profiles Stack
**File:** `infra/stacks/routing_profiles_stack.py`
**Class:** `RoutingProfilesStack`

**Key Methods:**
- Discovers routing profiles from exports
- References queue ARNs from queues stack
- Creates routing profiles with queue associations

### Modules Stack
**File:** `infra/stacks/modules_stack.py`
**Class:** `ModulesStack`

**Key Methods:**
- Discovers modules from exports
- References queue, Lambda, Lex bot ARNs
- Creates SSM parameters for module ARNs

### Flows Stack
**File:** `infra/stacks/connect_flows_stack.py`
**Class:** `ConnectFlowsStack`

**Key Methods:**
- Discovers flows from exports
- References all dependency ARNs (modules, queues, Lambdas, Lex bots, hours, other flows)
- Creates flows with resolved dependencies

---

## Verification Checklist

After updating Connect resources, verify:

- [ ] Resource exports exist in correct directories
- [ ] Dependencies are tracked correctly in resource JSON files
- [ ] Referenced resources exist (queues, modules, Lambdas, Lex bots, etc.)
- [ ] Manifest.json has correct deployment order
- [ ] Mapping files updated (`flow_module_lex_bedrock_mappings.json`, `arn_ssm_mappings.json`)
- [ ] CDK synthesis succeeds: `cdk synth`
- [ ] Stack dependencies are correct (hours → queues → routing profiles → modules → flows)
- [ ] SSM parameter paths match mappings
- [ ] Resource references resolve correctly

---

## Troubleshooting

### Issue: Flow Not Deploying

**Symptoms:** CDK synthesis succeeds but flow not created

**Solutions:**
1. Verify flow export exists in correct directory
2. Check flow dependencies are correct
3. Verify referenced resources exist
4. Check CDK logs for specific errors

### Issue: Dependency Not Resolved

**Symptoms:** Flow references resource but resource not found

**Solutions:**
1. Verify referenced resource exists in exports
2. Check resource name matches dependency name
3. Verify resource is deployed before flow (check deployment order)
4. Check SSM parameter paths match mappings

### Issue: Circular Dependency

**Symptoms:** CDK fails with circular dependency error

**Solutions:**
1. Check flows that reference each other
2. Verify deployment order in manifest.json
3. Review stack dependencies in deploy_stage.py
4. Break circular dependencies if possible

---

## Related Documentation

- `EXPORT_PROCESS_DOCUMENTATION.md` - Export process overview
- `CDK_UPDATE_GUIDE_LEX_BOTS.md` - Lex bot update guide
- `CDK_UPDATE_GUIDE_LAMBDAS.md` - Lambda update guide
- `CDK_UPDATE_GUIDE_DYNAMODB.md` - DynamoDB update guide
- `resources/README.md` - Resources directory structure

