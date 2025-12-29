# Cursor Prompt: Update CDK Code from New Exports

## Context

New exports have been generated from `export_scripts/main.py` and copied to the `resources/` folder. You need to analyze the changes and update the CDK code (`infra/`) to accurately accommodate these changes.

## Your Task

Analyze the exported resources and update the CDK infrastructure code to reflect any changes. Follow the comprehensive documentation and ensure all dependencies are correctly maintained.

## Step-by-Step Process

### Step 1: Identify What Changed

First, determine which resources have changed by comparing the new exports with the existing CDK code:

1. **Check Export Locations:**
   - `export_scripts/resources/` - New exports (temporary location)
   - `resources/` - Current resources (should match CDK expectations)
   - `export_scripts/output/` - Mapping files (flow_module_lex_bedrock_mappings.json, arn_ssm_mappings.json, lex_code_hook_mappings.json)

2. **Identify Changed Resource Types:**
   - **Lex Bots**: Check `export_scripts/resources/lexbots/` vs `resources/lexbots/`
   - **Lambda Functions**: Check `export_scripts/resources/lambdas/` vs `resources/lambdas/`
   - **DynamoDB Tables**: Check `export_scripts/dynamodb_exports/` vs `resources/dynamodb/` (if exists)
   - **Contact Flows**: Check `export_scripts/resources/connect/instances/{instance}/flows/` vs `resources/connect/instances/{instance}/flows/`
   - **Contact Flow Modules**: Check `export_scripts/resources/connect/instances/{instance}/contact_flow_modules/` vs `resources/connect/instances/{instance}/contact_flow_modules/`
   - **Queues**: Check `export_scripts/resources/connect/instances/{instance}/queues/` vs `resources/connect/instances/{instance}/queues/`
   - **Routing Profiles**: Check `export_scripts/resources/connect/instances/{instance}/routing_profiles/` vs `resources/connect/instances/{instance}/routing_profiles/`
   - **Hours of Operation**: Check `export_scripts/resources/connect/instances/{instance}/hours_of_operation/` vs `resources/connect/instances/{instance}/hours_of_operation/`

3. **Check Mapping Files for Changes:**
   - `export_scripts/output/flow_module_lex_bedrock_mappings.json` - Comprehensive resource mappings
   - `export_scripts/output/arn_ssm_mappings.json` - ARN to SSM parameter mappings
   - `export_scripts/output/lex_code_hook_mappings.json` - Lex bot to Lambda mappings

### Step 2: Reference Appropriate Documentation

Based on what changed, reference the appropriate update guide:

- **Lex Bots Changed**: See `docs/CDK_UPDATE_GUIDE_LEX_BOTS.md`
- **Lambda Functions Changed**: See `docs/CDK_UPDATE_GUIDE_LAMBDAS.md`
- **DynamoDB Tables Changed**: See `docs/CDK_UPDATE_GUIDE_DYNAMODB.md`
- **Flows/Modules/Queues Changed**: See `docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`
- **Export Process**: See `docs/EXPORT_PROCESS_DOCUMENTATION.md`
- **Quick Reference**: See `docs/CDK_UPDATE_GUIDES_INDEX.md`

### Step 3: Analyze Dependencies

For each changed resource, identify its dependencies:

1. **Lex Bot Dependencies:**
   - Lambda functions used as code hooks (check `lex_code_hook_mappings.json`)
   - Bedrock Knowledge Bases (check `flow_module_lex_bedrock_mappings.json` → `lex_bots` section)
   - IAM roles (check `resources/iam/roles/`)

2. **Lambda Dependencies:**
   - IAM roles (check `function.json` → `Role` field)
   - VPC configuration (check `function.json` → `VpcConfig`)
   - DynamoDB tables (check Lambda source code for table references)
   - Requirements.txt (check `resources/lambdas/{function-name}/requirements.txt`)

3. **Flow Dependencies:**
   - Modules (check `dependencies.modules` in flow JSON)
   - Queues (check `dependencies.queues` in flow JSON)
   - Lambdas (check `dependencies.lambdas` in flow JSON)
   - Lex bots (check `dependencies.lexBots` in flow JSON)
   - Hours of operation (check `dependencies.hours` in flow JSON)
   - Other flows (check `dependencies.flows` in flow JSON)

4. **Module Dependencies:**
   - Queues (check `dependencies.queues` in module JSON)
   - Lambdas (check `dependencies.lambdas` in module JSON)
   - Lex bots (check `dependencies.lexBots` in module JSON)
   - Hours of operation (check `dependencies.hours` in module JSON)

5. **Queue Dependencies:**
   - Hours of operation (check `HoursOfOperationId` in queue JSON)

6. **Routing Profile Dependencies:**
   - Queues (check `DefaultOutboundQueueId` and `QueueConfigs` in routing profile JSON)

### Step 4: Update CDK Code

Follow the specific update guide for each resource type. Key CDK files to check/modify:

#### Core CDK Files:

1. **`infra/app.py`**:
   - Verify instance configuration matches exports
   - Check project/environment mappings

2. **`infra/stacks/deploy_stage.py`**:
   - Verify stack dependencies match resource dependencies
   - Check resource discovery logic
   - Verify ARN passing between stacks

3. **`infra/stacks/lex_stack.py`** (LexBotsStack):
   - Verify bot discovery from `resources/lexbots/`
   - Check Lambda code hook references
   - Verify Bedrock KB associations
   - Check SSM parameter creation

4. **`infra/stacks/lambda_stack.py`** (LambdaStack):
   - Verify Lambda discovery from `resources/lambdas/`
   - Check Lambda whitelist in `config/project_profiles.py`
   - Verify IAM role references
   - Check VPC configuration
   - Verify requirements.txt usage

5. **`infra/stacks/dynamodb_stack.py`** (DynamoDBStack):
   - Verify table discovery from `resources/dynamodb/` or `dynamodb_exports/`
   - Check table schema matches exports
   - Verify GSI/LSI creation
   - Check SSM parameter creation

6. **`infra/stacks/connect_flows_stack.py`** (ConnectFlowsStack):
   - Verify flow discovery from `resources/connect/instances/{instance}/flows/`
   - Check flow dependencies resolution
   - Verify ARN mappings usage
   - Check SSM parameter references

7. **`infra/stacks/modules_stack.py`** (ModulesStack):
   - Verify module discovery from `resources/connect/instances/{instance}/contact_flow_modules/`
   - Check module dependencies resolution
   - Verify ARN mappings usage
   - Check SSM parameter references

8. **`infra/stacks/queues_stack.py`** (QueuesStack):
   - Verify queue discovery from `resources/connect/instances/{instance}/queues/`
   - Check hours of operation references
   - Verify SSM parameter creation

9. **`infra/stacks/routing_profiles_stack.py`** (RoutingProfilesStack):
   - Verify routing profile discovery from `resources/connect/instances/{instance}/routing_profiles/`
   - Check queue references
   - Verify queue ARN lookups

10. **`infra/stacks/hours_stack.py`** (HoursStack):
    - Verify hours discovery from `resources/connect/instances/{instance}/hours_of_operation/`
    - Check SSM parameter creation

11. **`infra/config/project_profiles.py`**:
    - Update Lambda whitelist if new Lambdas added
    - Update flow whitelist if new flows added
    - Update feature flags if needed

12. **`infra/config/domain_resources.py`**:
    - Update flow files if new flows added
    - Update module files if new modules added
    - Update Lex bot folder prefixes if new bots added

13. **`infra/config/lex_specs.py`**:
    - Update Lex bot specifications if bots changed
    - Update alias configurations if aliases changed

### Step 5: Verify ARN Mappings

1. **Check ARN Mappings File:**
   - Verify `export_scripts/output/arn_ssm_mappings.json` contains all resource ARNs
   - Check SSM parameter paths match CDK stack expectations
   - Verify format: `/connect/{project}/{environment}/{resource-type}/{resource-name}/arn`

2. **Verify SSM Parameter Paths in CDK:**
   - Check that CDK stacks create SSM parameters with paths matching `arn_ssm_mappings.json`
   - Verify parameter names are consistent across stacks
   - Check that flows/modules reference SSM parameters correctly

### Step 6: Verify Dependencies

1. **Check Stack Dependencies:**
   - Verify `deploy_stage.py` has correct `add_dependency()` calls
   - Ensure dependency order matches `manifest.json` → `deployOrder`:
     - hours → prompts → queues → routing_profiles → modules → flows

2. **Check Resource Dependencies:**
   - Verify all referenced resources exist in exports
   - Check that resource names match between exports and CDK code
   - Verify logical names match between `_export_map.json` and CDK references

3. **Check Cross-Stack References:**
   - Verify ARNs are passed correctly between stacks
   - Check SSM parameter references are correct
   - Verify token usage for cross-stack references

### Step 7: Verify CDK Synthesis

Before making changes, verify current state:

```bash
cd infra
cdk synth
```

After making changes, verify again:

```bash
cdk synth
```

Check for:
- Missing resource references
- Invalid SSM parameter paths
- Circular dependencies
- Missing stack dependencies

### Step 8: Specific Update Scenarios

#### Scenario A: New Lex Bot Added

1. **Check Export:**
   - Verify bot exists in `export_scripts/resources/lexbots/{bot-name}/`
   - Check `Bot.json` for bot ID (`identifier` field)
   - Verify Lambda code hooks in `lex_code_hook_mappings.json`
   - Verify Bedrock KB associations in `flow_module_lex_bedrock_mappings.json`

2. **Update CDK:**
   - Verify `LexBotsStack` auto-discovers bot (no changes needed if auto-discovery enabled)
   - If using whitelist, add bot to whitelist in `config/project_profiles.py`
   - Verify Lambda dependencies are discovered
   - Verify Bedrock KB dependencies are handled
   - Check SSM parameter creation matches `arn_ssm_mappings.json`

3. **Update Flows/Modules:**
   - If flows reference the bot, verify dependencies are updated
   - Check flow JSON files have correct `dependencies.lexBots` entries

#### Scenario B: Lambda Function Updated

1. **Check Export:**
   - Verify Lambda exists in `export_scripts/resources/lambdas/{function-name}/`
   - Check `function.json` for configuration changes
   - Check `requirements.txt` for dependency changes
   - Check `src/` for code changes
   - Verify IAM role in `function.json` → `Role` field
   - Check VPC config if applicable

2. **Update CDK:**
   - Verify `LambdaStack` discovers Lambda (check `discover_lambdas()` or `additional_function_names`)
   - If using whitelist, ensure Lambda is in whitelist
   - Verify IAM role exists in `resources/iam/roles/`
   - Check VPC configuration matches exports
   - Verify requirements.txt is used correctly

3. **Update Dependencies:**
   - If Lambda uses DynamoDB, verify table references
   - If Lambda is used by Lex bots, verify code hook mappings
   - If Lambda is used by flows, verify flow dependencies

#### Scenario C: New Flow Added

1. **Check Export:**
   - Verify flow exists in `export_scripts/resources/connect/instances/{instance}/flows/{flow-name}.json`
   - Check `dependencies` section for all dependencies
   - Verify `manifest.json` includes flow in inventory
   - Check `_export_map.json` for ID → logical name mapping

2. **Update CDK:**
   - Verify `ConnectFlowsStack` discovers flow (check discovery logic)
   - If using whitelist, add flow to whitelist
   - Verify all dependencies are resolved:
     - Modules: Check `module_params` passed to stack
     - Queues: Check `queue_params` passed to stack
     - Lambdas: Check `lambda_arns_by_name` passed to stack
     - Lex bots: Check `lex_arns` passed to stack
     - Hours: Check `hours_arns` passed to stack
   - Verify ARN mappings are used correctly
   - Check SSM parameter references match `arn_ssm_mappings.json`

3. **Update Configuration:**
   - If flow is domain-specific, update `config/domain_resources.py`
   - If flow needs feature flags, update `config/project_profiles.py`

#### Scenario D: Queue Updated with New Hours Dependency

1. **Check Export:**
   - Verify queue exists in `export_scripts/resources/connect/instances/{instance}/queues/{queue-name}.json`
   - Check `HoursOfOperationId` field references correct hours
   - Verify hours exists in `export_scripts/resources/connect/instances/{instance}/hours_of_operation/`

2. **Update CDK:**
   - Verify `QueuesStack` references hours ARN correctly
   - Check `hours_arns` parameter passed from `HoursStack`
   - Verify hours ARN lookup matches queue's `HoursOfOperationId`
   - Check SSM parameter creation

#### Scenario E: Module Updated with New Dependencies

1. **Check Export:**
   - Verify module exists in `export_scripts/resources/connect/instances/{instance}/contact_flow_modules/{module-name}.json`
   - Check `dependencies` section for all dependencies
   - Verify dependencies exist in exports

2. **Update CDK:**
   - Verify `ModulesStack` resolves all dependencies:
     - Queue ARNs from `queue_arns` parameter
     - Lambda ARNs from `lambda_arns_by_name` parameter
     - Lex bot ARNs from `lex_arns` or `lex_attribute_params` parameter
   - Verify ARN mappings are used correctly
   - Check SSM parameter creation matches `arn_ssm_mappings.json`

### Step 9: Validation Checklist

Before completing, verify:

- [ ] All changed resources are discovered by CDK stacks
- [ ] All dependencies are resolved correctly
- [ ] SSM parameter paths match `arn_ssm_mappings.json`
- [ ] Stack dependencies are correct in `deploy_stage.py`
- [ ] Resource names match between exports and CDK code
- [ ] Logical names match between `_export_map.json` and CDK references
- [ ] ARN mappings are used correctly in flow/module processing
- [ ] IAM roles are exported and referenced correctly
- [ ] VPC configurations match exports (if applicable)
- [ ] Requirements.txt files are correct (for Python Lambdas)
- [ ] CDK synthesis succeeds: `cdk synth`
- [ ] No circular dependencies exist
- [ ] All whitelists are updated (if using whitelist approach)

### Step 10: Documentation References

Always reference these documentation files:

1. **`docs/EXPORT_PROCESS_DOCUMENTATION.md`**:
   - Export directory structure
   - File locations and formats
   - Mapping file explanations

2. **`docs/CDK_UPDATE_GUIDE_LEX_BOTS.md`**:
   - Lex bot update process
   - Lambda code hook handling
   - Bedrock KB associations

3. **`docs/CDK_UPDATE_GUIDE_LAMBDAS.md`**:
   - Lambda update process
   - IAM role handling
   - VPC configuration
   - Requirements.txt handling

4. **`docs/CDK_UPDATE_GUIDE_DYNAMODB.md`**:
   - DynamoDB update process
   - Schema changes
   - GSI/LSI handling

5. **`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`**:
   - Flow/module/queue update process
   - Dependency management
   - Resource hierarchy

6. **`docs/CDK_UPDATE_GUIDES_INDEX.md`**:
   - Quick reference for which guide to use
   - Common workflows
   - Dependency chains

7. **`infra/README.md`**:
   - CDK infrastructure overview
   - Stack architecture
   - Configuration management

8. **`resources/README.md`**:
   - Resource directory structure
   - File formats
   - CDK contract (manifest.json)

## Important Notes

1. **Always verify exports exist** before updating CDK code
2. **Check dependencies first** - ensure all referenced resources exist
3. **Follow dependency order** - resources must be created before dependents
4. **Verify SSM parameter paths** - must match `arn_ssm_mappings.json`
5. **Test CDK synthesis** - always run `cdk synth` after changes
6. **Maintain consistency** - resource names, logical names, and ARNs must be consistent
7. **Check whitelists** - if using whitelist approach, update accordingly
8. **Verify auto-discovery** - most resources are auto-discovered, verify discovery logic works

## Common Pitfalls to Avoid

1. **Missing Dependencies**: Not checking that all dependencies exist before updating
2. **Incorrect SSM Paths**: Not matching SSM parameter paths with `arn_ssm_mappings.json`
3. **Wrong Resource Names**: Using incorrect resource names or logical names
4. **Missing Stack Dependencies**: Not updating `add_dependency()` calls in `deploy_stage.py`
5. **Circular Dependencies**: Creating circular dependencies between stacks
6. **Incorrect ARN Mappings**: Not using ARN mappings correctly in flow/module processing
7. **Missing Whitelist Updates**: Forgetting to update whitelists if using whitelist approach
8. **Incomplete Discovery**: Not verifying that auto-discovery finds new resources

## Output Format

When updating CDK code, provide:

1. **Summary of Changes**: What resources changed and what CDK files were modified
2. **Dependency Analysis**: What dependencies were identified and how they're handled
3. **CDK File Changes**: Specific changes made to each CDK file
4. **Verification Steps**: How to verify the changes are correct
5. **Next Steps**: What needs to be done next (e.g., copy exports to resources/, run cdk synth)

## Example Workflow

```
1. User runs: python export_scripts/main.py --profile ocfo_test --region us-east-1
2. Exports are generated in export_scripts/resources/
3. User copies exports to resources/ folder
4. User asks: "Update CDK code to accommodate new exports"
5. AI analyzes exports and identifies changes
6. AI references appropriate documentation
7. AI updates CDK code following the guide
8. AI verifies dependencies and synthesis
9. AI provides summary of changes
```

## Remember

- **Accuracy is critical** - CDK code must accurately reflect exported resources
- **Dependencies matter** - All dependencies must be correctly maintained
- **Documentation is your guide** - Always reference the appropriate update guide
- **Verify everything** - Always run `cdk synth` to verify changes
- **Think comprehensively** - Consider all affected resources and dependencies

