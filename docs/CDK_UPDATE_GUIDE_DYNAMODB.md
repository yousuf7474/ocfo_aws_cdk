# CDK Update Guide: DynamoDB Tables

## Overview

This guide explains how to update CDK code when DynamoDB tables are modified, including changes to table schemas, indexes, or when tables are added or removed.

---

## When to Update CDK Code

Update CDK code when:
- DynamoDB table schema changes (attributes, key schema)
- Global Secondary Index (GSI) is added, modified, or removed
- Local Secondary Index (LSI) is added, modified, or removed
- Table configuration changes (provisioned throughput, on-demand, etc.)
- A new DynamoDB table is added
- A DynamoDB table is removed
- Table is referenced by new flows/modules/Lambdas

---

## Understanding DynamoDB References

### DynamoDB Table Names

DynamoDB tables are identified by their **table name** (e.g., `oft-aws-test-faq-content`).

### DynamoDB References in Flows/Modules/Lambdas

DynamoDB tables are referenced using **table ARNs**:
```
arn:aws:dynamodb:<region>:<account>:table/<table-name>
```

Example:
```
arn:aws:dynamodb:us-east-1:647132523552:table/oft-aws-test-faq-content
```

### Mapping Files

DynamoDB information is tracked in:
1. **`resources/flow_module_lex_bedrock_mappings.json`** - Maps DynamoDB ARNs to table names
2. **`resources/arn_ssm_mappings.json`** - Maps DynamoDB ARNs to SSM parameter paths

---

## Step-by-Step Update Process

### Step 1: Re-export Resources

After updating a DynamoDB table in AWS, re-run the export:

```bash
python export_scripts/main.py --profile <profile> --region <region>
```

This will:
- Export the updated DynamoDB table schema and configuration
- Update mapping files with new DynamoDB information
- Update flow/module dependencies if DynamoDB references changed

### Step 2: Verify DynamoDB Export

Check that the table was exported correctly:

```powershell
# Check DynamoDB export exists
Test-Path "export_scripts\dynamodb_exports\<table-name>.json"

# Verify table configuration
$tableConfig = Get-Content "export_scripts\dynamodb_exports\<table-name>.json" | ConvertFrom-Json
Write-Host "Table Name: $($tableConfig.TableName)"
Write-Host "Table ARN: $($tableConfig.TableArn)"
Write-Host "Key Schema: $($tableConfig.KeySchema | ConvertTo-Json)"
Write-Host "Attribute Definitions: $($tableConfig.AttributeDefinitions | ConvertTo-Json)"
```

### Step 3: Check Table Schema

Verify table schema is correct:

```powershell
# View table schema
$tableConfig = Get-Content "export_scripts\dynamodb_exports\<table-name>.json" | ConvertFrom-Json

Write-Host "Key Schema:"
$tableConfig.KeySchema | ForEach-Object {
    Write-Host "  - $($_.AttributeName): $($_.KeyType)"
}

Write-Host "`nAttribute Definitions:"
$tableConfig.AttributeDefinitions | ForEach-Object {
    Write-Host "  - $($_.AttributeName): $($_.AttributeType)"
}

# Check for Global Secondary Indexes
if ($tableConfig.GlobalSecondaryIndexes) {
    Write-Host "`nGlobal Secondary Indexes:"
    $tableConfig.GlobalSecondaryIndexes | ForEach-Object {
        Write-Host "  - $($_.IndexName)"
    }
}

# Check for Local Secondary Indexes
if ($tableConfig.LocalSecondaryIndexes) {
    Write-Host "`nLocal Secondary Indexes:"
    $tableConfig.LocalSecondaryIndexes | ForEach-Object {
        Write-Host "  - $($_.IndexName)"
    }
}
```

### Step 4: Check DynamoDB Dependencies

Verify where the table is referenced:

#### 4.1. Check Flow/Module References

```powershell
# Check flow_module_lex_bedrock_mappings.json
$mappings = Get-Content "export_scripts\output\flow_module_lex_bedrock_mappings.json" | ConvertFrom-Json

# Find flows/modules using this DynamoDB table
$tableArn = "arn:aws:dynamodb:us-east-1:647132523552:table:<table-name>"

# Search in environments
foreach ($envName in $mappings.environments.PSObject.Properties.Name) {
    $env = $mappings.environments.$envName
    
    # Check flows
    foreach ($flow in $env.contact_flows) {
        if ($flow.dynamodb_tables -contains $tableArn) {
            Write-Host "Flow '$($flow.flow_name)' uses DynamoDB table"
        }
    }
    
    # Check modules
    foreach ($module in $env.contact_flow_modules) {
        if ($module.dynamodb_tables -contains $tableArn) {
            Write-Host "Module '$($module.module_name)' uses DynamoDB table"
        }
    }
}
```

#### 4.2. Check Lambda References

DynamoDB tables are typically referenced in Lambda function code. Check Lambda source code:

```powershell
# Search Lambda source code for table name
$tableName = "<table-name>"
Get-ChildItem "export_scripts\resources\lambdas" -Recurse -Filter "*.py" | 
    Select-String -Pattern $tableName | 
    ForEach-Object {
        Write-Host "Found in: $($_.Path)"
        Write-Host "  Line: $($_.Line)"
    }
```

### Step 5: Update CDK Stack Configuration

#### 5.1. Verify DynamoDB Stack Discovery

The `DynamoDBStack` should discover tables from `dynamodb_exports/` or `resources/dynamodb/`. Ensure your table export exists:

```powershell
# Verify table export exists
Test-Path "export_scripts\dynamodb_exports\<table-name>.json"
```

#### 5.2. Check DynamoDB Stack Configuration

**Location:** `infra/stacks/dynamodb_stack.py` or similar

Verify the DynamoDB stack reads from the correct location:

```python
# DynamoDB stack should read from dynamodb_exports or resources/dynamodb
# Example:
table_config = load_table_config("dynamodb_exports/<table-name>.json")
```

**Action Required:**
- Ensure DynamoDB stack reads from `dynamodb_exports/` directory
- Or copy exports to `resources/dynamodb/` if stack expects that location

#### 5.3. Verify Table Schema in CDK

**Location:** `infra/stacks/dynamodb_stack.py`

Verify CDK stack creates table with correct schema:

```python
# CDK should read schema from exported JSON
table = dynamodb.Table(
    self,
    "Table",
    table_name=table_config["TableName"],
    partition_key=dynamodb.Attribute(
        name=table_config["KeySchema"][0]["AttributeName"],
        type=dynamodb.AttributeType.STRING  # or NUMBER
    ),
    # ... other configuration
)
```

**Action Required:**
- Verify CDK reads key schema from exported JSON
- Verify attribute definitions match exported schema
- Update CDK if schema structure changed

#### 5.4. Verify Global Secondary Indexes (GSI)

If table has GSIs, verify CDK creates them:

```powershell
# Check for GSIs in export
$tableConfig = Get-Content "export_scripts\dynamodb_exports\<table-name>.json" | ConvertFrom-Json
if ($tableConfig.GlobalSecondaryIndexes) {
    Write-Host "GSIs found:"
    $tableConfig.GlobalSecondaryIndexes | ForEach-Object {
        Write-Host "  - $($_.IndexName)"
        Write-Host "    Key Schema: $($_.KeySchema | ConvertTo-Json)"
    }
}
```

**Action Required:**
- Verify CDK stack creates GSIs from exported configuration
- Update CDK if GSI structure changed

#### 5.5. Verify Local Secondary Indexes (LSI)

If table has LSIs, verify CDK creates them:

```powershell
# Check for LSIs in export
$tableConfig = Get-Content "export_scripts\dynamodb_exports\<table-name>.json" | ConvertFrom-Json
if ($tableConfig.LocalSecondaryIndexes) {
    Write-Host "LSIs found:"
    $tableConfig.LocalSecondaryIndexes | ForEach-Object {
        Write-Host "  - $($_.IndexName)"
        Write-Host "    Key Schema: $($_.KeySchema | ConvertTo-Json)"
    }
}
```

**Action Required:**
- Verify CDK stack creates LSIs from exported configuration
- Update CDK if LSI structure changed

#### 5.6. Verify SSM Parameter Creation

DynamoDB stack should create SSM parameters for table ARN and name:

**Location:** `infra/stacks/dynamodb_stack.py`

```python
# CDK should create SSM parameters
ssm.StringParameter(
    self,
    "TableArnParam",
    parameter_name=f"/connect/{project}/{environment}/dynamodb/{table_name}/arn",
    string_value=table.table_arn,
)

ssm.StringParameter(
    self,
    "TableNameParam",
    parameter_name=f"/connect/{project}/{environment}/dynamodb/{table_name}/name",
    string_value=table.table_name,
)
```

**Action Required:**
- Verify SSM parameter paths match mappings in `arn_ssm_mappings.json`
- Update CDK if SSM parameter paths changed

### Step 6: Update ARN Mappings

The export process automatically updates `arn_ssm_mappings.json`. Verify the mappings:

```powershell
# Check ARN mappings
$arnMappings = Get-Content "export_scripts\output\arn_ssm_mappings.json" | ConvertFrom-Json

# Find mappings for your DynamoDB table
$tableArn = "arn:aws:dynamodb:us-east-1:647132523552:table:<table-name>"
if ($arnMappings.arn_to_ssm_parameter.$tableArn) {
    Write-Host "SSM Path: $($arnMappings.arn_to_ssm_parameter.$tableArn)"
}
```

**Expected SSM Path Format:**
```
/connect/<environment>/dynamodb/<table-name>/arn
```

Example:
```
/connect/oft-aws-test/dynamodb/oft-aws-test-faq-content/arn
```

### Step 7: Update Flow/Module Dependencies

If flows or modules reference the DynamoDB table, verify dependencies are updated:

**Location:** `resources/connect/instances/<instance>/flows/<flow-name>.json`

Check the `dependencies` section (if DynamoDB dependencies are tracked):

```json
{
  "dependencies": {
    "dynamodb_tables": [
      "oft-aws-test-faq-content"
    ]
  }
}
```

**Note:** DynamoDB dependencies may not be explicitly tracked in flow dependencies. Check Lambda code that uses the table.

### Step 8: Update Lambda Environment Variables

If Lambdas reference DynamoDB tables, verify environment variables are set:

**Location:** `resources/lambdas/<function-name>/function.json`

Check `Environment.Variables`:

```json
{
  "Environment": {
    "Variables": {
      "TABLE_NAME": "oft-aws-test-faq-content",
      "TABLE_ARN": "arn:aws:dynamodb:us-east-1:647132523552:table/oft-aws-test-faq-content"
    }
  }
}
```

**Action Required:**
- Update Lambda environment variables if table name changed
- Verify Lambda stack sets environment variables from SSM parameters

### Step 9: Copy Updated Resources

After verifying exports, copy to appropriate location:

```powershell
# Copy DynamoDB export (if stack expects it in resources/)
if (-not (Test-Path "resources\dynamodb")) {
    New-Item -ItemType Directory -Path "resources\dynamodb" -Force
}

Copy-Item -Path "export_scripts\dynamodb_exports\<table-name>.json" -Destination "resources\dynamodb\" -Force

# Copy updated mapping files
Copy-Item -Path "export_scripts\output\flow_module_lex_bedrock_mappings.json" -Destination "resources\" -Force
Copy-Item -Path "export_scripts\output\arn_ssm_mappings.json" -Destination "resources\" -Force
```

### Step 10: Verify CDK Synthesis

Test that CDK can synthesize correctly:

```bash
cdk synth
```

Check for:
- DynamoDB stack includes your table
- Table schema matches exported configuration
- GSIs/LSIs are created correctly
- SSM parameters are created
- SSM parameter paths match mappings
- Lambda environment variables reference correct table

---

## Common Scenarios

### Scenario 1: DynamoDB Table Schema Updated

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated table export: `Copy-Item export_scripts\dynamodb_exports\<table-name>.json resources\dynamodb\ -Force`
3. Copy updated mapping files
4. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify CDK reads schema from exported JSON
- Update CDK if schema structure changed significantly

### Scenario 2: Global Secondary Index Added

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated table export: `Copy-Item export_scripts\dynamodb_exports\<table-name>.json resources\dynamodb\ -Force`
3. Verify GSI configuration in export
4. Verify CDK creates GSI
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify CDK reads GSI configuration from exported JSON
- Update CDK if GSI creation logic needs changes

### Scenario 3: DynamoDB Table Configuration Updated (Throughput, On-Demand)

**Steps:**
1. Re-export resources: `python export_scripts/main.py`
2. Copy updated table export: `Copy-Item export_scripts\dynamodb_exports\<table-name>.json resources\dynamodb\ -Force`
3. Verify configuration in export
4. Verify CDK uses correct configuration
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Verify CDK reads configuration from exported JSON
- Update CDK if configuration structure changed

### Scenario 4: New DynamoDB Table Added

**Steps:**
1. Export resources: `python export_scripts/main.py`
2. Copy new table export: `Copy-Item export_scripts\dynamodb_exports\<new-table-name>.json resources\dynamodb\ -Force`
3. Copy updated mapping files
4. Update Lambda environment variables if Lambdas use the table
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Ensure DynamoDB stack discovers new table
- Add to table whitelist if using whitelist approach
- Update Lambda environment variables if needed

### Scenario 5: DynamoDB Table Removed

**Steps:**
1. Remove table export: `Remove-Item resources\dynamodb\<table-name>.json -Force`
2. Re-export to update mappings: `python export_scripts/main.py`
3. Copy updated mapping files
4. Remove table references from Lambda environment variables
5. Verify CDK synthesis: `cdk synth`

**CDK Changes Required:**
- Remove table from DynamoDB stack
- Remove table from whitelist if using whitelist approach
- Update Lambda environment variables

---

## CDK Stack Locations

### DynamoDB Stack
**File:** `infra/stacks/dynamodb_stack.py` or similar
**Class:** `DynamoDBStack` or similar

**Key Methods:**
- Discovers tables from `dynamodb_exports/` or `resources/dynamodb/`
- Creates DynamoDB tables with correct schema
- Creates GSIs and LSIs
- Creates SSM parameters for table ARNs and names

### Lambda Stack
**File:** `infra/stacks/lambda_stack.py`
**Class:** `LambdaStack`

**Key Methods:**
- Sets Lambda environment variables for DynamoDB tables
- References DynamoDB table ARNs/names from SSM parameters

---

## Verification Checklist

After updating DynamoDB resources, verify:

- [ ] Table export exists in `dynamodb_exports/<table-name>.json` or `resources/dynamodb/`
- [ ] Table schema is correct (key schema, attributes)
- [ ] GSIs are exported correctly (if applicable)
- [ ] LSIs are exported correctly (if applicable)
- [ ] Table configuration is correct (throughput, on-demand, etc.)
- [ ] Mapping files updated (`flow_module_lex_bedrock_mappings.json`, `arn_ssm_mappings.json`)
- [ ] Lambda environment variables updated (if Lambdas use table)
- [ ] CDK synthesis succeeds: `cdk synth`
- [ ] DynamoDB stack includes table
- [ ] SSM parameter paths match mappings

---

## Troubleshooting

### Issue: Table Not Deploying

**Symptoms:** CDK synthesis succeeds but table not created

**Solutions:**
1. Verify table export exists in correct location
2. Check DynamoDB stack discovery logic
3. Verify table export JSON is valid
4. Check CDK logs for specific errors

### Issue: Schema Mismatch

**Symptoms:** Table deploys but schema doesn't match

**Solutions:**
1. Verify exported schema matches AWS table schema
2. Check CDK reads schema from exported JSON correctly
3. Verify attribute types match (STRING, NUMBER, BINARY)
4. Check key schema order matches export

### Issue: GSI/LSI Not Created

**Symptoms:** Table deploys but indexes missing

**Solutions:**
1. Verify GSI/LSI configuration in exported JSON
2. Check CDK creates indexes from exported configuration
3. Verify index key schema matches export
4. Check CDK logs for index creation errors

### Issue: SSM Parameter Mismatch

**Symptoms:** Lambda references table but SSM parameter not found

**Solutions:**
1. Verify `arn_ssm_mappings.json` contains table ARN
2. Check SSM parameter path matches mapping
3. Verify DynamoDB stack creates SSM parameter
4. Check parameter name format matches expected pattern

---

## Related Documentation

- `EXPORT_PROCESS_DOCUMENTATION.md` - Export process overview
- `CDK_UPDATE_GUIDE_LAMBDAS.md` - Lambda update guide
- `CDK_UPDATE_GUIDE_FLOWS.md` - Flow update guide
- `resources/README.md` - Resources directory structure

