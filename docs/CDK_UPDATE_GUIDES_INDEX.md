# CDK Update Guides Index

## Overview

This index provides quick access to all CDK update guides for maintaining and updating AWS resources in the CDK codebase.

---

## Documentation Files

### 1. Export Process Documentation
**File:** `EXPORT_PROCESS_DOCUMENTATION.md`

**Purpose:** Explains the export pipeline process, how to run exports, and how to move exported files to the `resources/` folder.

**Key Topics:**
- Running the export pipeline (`main.py`)
- Export directory structure
- Moving exports to `resources/` folder
- Verification steps
- Troubleshooting export issues

**When to Use:** Before updating any resources, understand the export process.

---

### 2. Lex Bot Update Guide
**File:** `CDK_UPDATE_GUIDE_LEX_BOTS.md`

**Purpose:** Step-by-step guide for updating CDK code when Lex bots are modified, including Lambda and Bedrock KB dependencies.

**Key Topics:**
- Understanding Lex bot references and bot IDs
- Updating CDK when Lex bots change
- Handling Lambda code hook dependencies
- Handling Bedrock Knowledge Base dependencies
- Common scenarios and troubleshooting

**When to Use:** When Lex bots are updated, added, or removed.

---

### 3. Lambda Update Guide
**File:** `CDK_UPDATE_GUIDE_LAMBDAS.md`

**Purpose:** Step-by-step guide for updating CDK code when Lambda functions are modified, including code, configuration, and dependencies.

**Key Topics:**
- Understanding Lambda references
- Updating Lambda code and configuration
- Handling Lambda dependencies (requirements.txt)
- Handling IAM role and VPC configuration
- Common scenarios and troubleshooting

**When to Use:** When Lambda functions are updated, added, or removed.

---

### 4. DynamoDB Update Guide
**File:** `CDK_UPDATE_GUIDE_DYNAMODB.md`

**Purpose:** Step-by-step guide for updating CDK code when DynamoDB tables are modified, including schema changes and indexes.

**Key Topics:**
- Understanding DynamoDB references
- Updating table schemas
- Handling Global Secondary Indexes (GSI)
- Handling Local Secondary Indexes (LSI)
- Common scenarios and troubleshooting

**When to Use:** When DynamoDB tables are updated, added, or removed.

---

### 5. Flows, Modules, Queues Update Guide
**File:** `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`

**Purpose:** Comprehensive guide for updating CDK code when Connect resources (flows, modules, queues, routing profiles, hours of operation) are modified.

**Key Topics:**
- Understanding resource dependencies and hierarchy
- Updating flows with dependencies on modules, queues, Lambdas, Lex bots, other flows
- Updating modules with dependencies
- Updating queues with dependencies on hours of operation
- Updating routing profiles with dependencies on queues
- Common scenarios and troubleshooting

**When to Use:** When Connect resources (flows, modules, queues, routing profiles, hours) are updated, added, or removed.

---

## Quick Reference: Which Guide to Use

| Resource Type | Guide | Key Dependencies |
|--------------|------|------------------|
| Lex Bot | `CDK_UPDATE_GUIDE_LEX_BOTS.md` | Lambdas, Bedrock KBs |
| Lambda Function | `CDK_UPDATE_GUIDE_LAMBDAS.md` | IAM roles, VPC configs |
| DynamoDB Table | `CDK_UPDATE_GUIDE_DYNAMODB.md` | Lambda env vars |
| Contact Flow | `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` | Modules, Queues, Lambdas, Lex bots, Hours, Other flows |
| Contact Flow Module | `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` | Queues, Lambdas, Lex bots, Hours |
| Queue | `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` | Hours of Operation |
| Routing Profile | `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` | Queues |
| Hours of Operation | `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` | None |

---

## Common Workflow

### 1. Export Resources
Always start by exporting resources from AWS:

```bash
python export_scripts/main.py --profile <profile> --region <region>
```

See: `EXPORT_PROCESS_DOCUMENTATION.md`

### 2. Identify What Changed
Determine which resources were modified:
- Lex bots?
- Lambdas?
- DynamoDB tables?
- Flows/modules/queues?

### 3. Follow Appropriate Guide
Use the relevant guide based on what changed:
- Lex bot changes → `CDK_UPDATE_GUIDE_LEX_BOTS.md`
- Lambda changes → `CDK_UPDATE_GUIDE_LAMBDAS.md`
- DynamoDB changes → `CDK_UPDATE_GUIDE_DYNAMODB.md`
- Flow/module/queue changes → `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`

### 4. Handle Dependencies
If a resource has dependencies, check those guides too:
- Flow uses Lambda → Check Lambda guide
- Flow uses Lex bot → Check Lex bot guide
- Lex bot uses Lambda → Check Lambda guide

### 5. Copy Resources
After verifying exports, copy to `resources/` folder:

See: `EXPORT_PROCESS_DOCUMENTATION.md` - Step 3

### 6. Verify CDK Synthesis
Test that CDK can synthesize correctly:

```bash
cdk synth
```

---

## Dependency Chain Examples

### Example 1: Flow Uses Lambda and Lex Bot

**Resources Changed:**
- Flow updated
- Lambda updated (used by flow)
- Lex bot updated (used by flow)

**Guides to Follow:**
1. `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` - For flow updates
2. `CDK_UPDATE_GUIDE_LAMBDAS.md` - For Lambda updates
3. `CDK_UPDATE_GUIDE_LEX_BOTS.md` - For Lex bot updates

**Order:**
1. Export all resources
2. Update Lambda (must exist before flow references it)
3. Update Lex bot (must exist before flow references it)
4. Update flow (references Lambda and Lex bot)

### Example 2: Lex Bot Uses Lambda and Bedrock KB

**Resources Changed:**
- Lex bot updated
- Lambda updated (code hook)
- Bedrock KB updated (associated with bot)

**Guides to Follow:**
1. `CDK_UPDATE_GUIDE_LEX_BOTS.md` - For Lex bot updates
2. `CDK_UPDATE_GUIDE_LAMBDAS.md` - For Lambda updates
3. Bedrock KB guide (if available)

**Order:**
1. Export all resources
2. Update Lambda (must exist before Lex bot references it)
3. Update Bedrock KB (must exist before Lex bot references it)
4. Update Lex bot (references Lambda and Bedrock KB)

### Example 3: Queue Uses Hours of Operation

**Resources Changed:**
- Queue updated
- Hours of operation updated

**Guides to Follow:**
1. `CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` - For both resources

**Order:**
1. Export all resources
2. Update hours of operation (must exist before queue references it)
3. Update queue (references hours)

---

## Key Concepts

### Resource Dependencies

Resources have dependencies that must be created in order:

1. **Hours of Operation** - No dependencies
2. **Prompts** - No dependencies
3. **Queues** - Depend on hours
4. **Routing Profiles** - Depend on queues
5. **Modules** - Depend on queues, Lambdas, Lex bots, hours
6. **Flows** - Depend on modules, queues, Lambdas, Lex bots, hours, other flows

### Mapping Files

Three key mapping files track resource relationships:

1. **`flow_module_lex_bedrock_mappings.json`** - Comprehensive mappings of all resources
2. **`arn_ssm_mappings.json`** - ARN to SSM parameter path mappings
3. **`lex_code_hook_mappings.json`** - Lex bot to Lambda mappings

### SSM Parameters

Resources are referenced via SSM parameters for environment-agnostic deployment:

- Format: `/connect/<environment>/<resource-type>/<resource-name>/arn`
- Example: `/connect/oft-aws-test/lambdas/my-function/arn`

---

## Troubleshooting

### Issue: Don't Know Which Guide to Use

**Solution:** Identify the primary resource that changed:
- If Lex bot changed → Lex bot guide
- If Lambda changed → Lambda guide
- If flow changed → Flows guide
- Then check dependencies

### Issue: Multiple Resources Changed

**Solution:** Follow guides in dependency order:
1. Resources with no dependencies first (hours, prompts)
2. Resources with dependencies next (queues, Lambdas, Lex bots)
3. Resources with many dependencies last (flows, modules)

### Issue: Dependencies Not Resolving

**Solution:** 
1. Verify all dependencies are exported
2. Check mapping files are updated
3. Verify SSM parameter paths match mappings
4. Check CDK stack dependencies are correct

---

## Related Documentation

- `EXPORT_DOCUMENTATION.md` - Detailed export file formats and ARN mapping system
- `EXPORT_FILES_README.md` - Resource directory structure and file formats
- `EXPORT_QUICK_REFERENCE.md` - Quick reference guide for common tasks
- `resources/README.md` - Resources directory structure

---

## Summary

These guides provide comprehensive instructions for updating CDK code when AWS resources change. Always:

1. **Export first** - Run `main.py` to export resources
2. **Follow the guide** - Use the appropriate guide for the resource type
3. **Check dependencies** - Verify all dependencies are updated
4. **Copy resources** - Move exports to `resources/` folder
5. **Verify synthesis** - Test CDK synthesis before deploying

For detailed information, refer to the specific guide for your resource type.

